"""verifyhyphens.py: verify.py's checks of the words broken by a hyphen at a line end and of those split inside a line.

    hyphen_section(log, mismatches)      the joined line-end pairs (#176, checklist 3.3), counted
    split_section(log, mismatches)       the joined words with a space inside (#177), counted
    with_tags_around(section, under)     split_section's result, with the joined words that a tag's own spoken text hides
    read_scan(before, after, …)          the soft hyphens that apply.py put on scanned pages, each one found again in the finished PDF
    scan_section(…)                      the same with the tags over them, counted
    page_marks(before, after, …)         opened: page number -> what read_scan needs of that page (for lib/pagework.each)
    changed_text(pages, section)         the pages whose text changed, with those where such a character is not the one recorded

A scanned page's line-end hyphen is drawn as a soft hyphen in a hidden font of the pipeline's own (lib/lineendfont.py). Nothing else on the page
changes, and it is no rewritten OCR text. An older run left the hyphen and put a mark around it in the page's content,
/Span <</ActualText U+00AD>> BDC … EMC; its records say no `way`, and they are checked as before. read_scan trusts nothing in apply.py's log but
where to look. It reads the finished PDF twice, by pikepdf (the font, the code, how it is drawn) and by pdfplumber (the character, where it
stands), and holds it against the input. Every character of the hidden font has to be one that the log names, or one that the input had at
the same place, and every one that the log names has to be there. One that the input had is checked as strictly as a new one: its font, what it
says, how it is drawn, where it stands and the tag over it.

When any of that fails, the page counts as one whose text changed (Scan.unproven, changed_text); when the page isn't known, every page does. The
marks of older runs are no part of this: what is wrong with one of them is a problem of the section and nothing more.

How a place in the log (log['scan_hyphens']['written']) is read:
- `stream`: 'page' for the page's own content, else "N G", the number that the form had in the PDF apply.py read. Saving gives the
  objects new numbers, so the number is looked up on that page of the input, and the form drawn under the same names is taken.
- `op_index`: which soft-hyphen mark of that marked content it is, counted from 0 in the order they are drawn, with those the input had. The
  characters of the hidden font and the spoken texts that say soft hyphen are counted together.
- `char`: which character of that marked content the hyphen is, counted from 0 in the order they are drawn, with every space and every
  letter. `at`: where it stands on the page [x0, top]. A page can break the same word twice, so only these two tell which hyphen is meant.
- `a`, `b`, `hyphen`: the letters before the hyphen, the start of the next word, and the character that the page prints.
- `way`, `font`, `code`, `width`: 'soft_hyphen_font', the hidden font's name, the character's code in it and its width.
A record without `char` or `at` proves nothing: its mark is a problem.
"""

import collections
import contextlib
import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from typing import Any, NamedTuple

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page
from lib import contentops, hyphens, lineendfont, mcsplit, noroomwords, pagework, tagfix

import pdfplumber
import pikepdf

SOFT = '\u00ad'
SOFT_BYTES = b'\xfe\xff\x00\xad'  # U+00AD as a PDF text string: UTF-16BE with its byte order mark
HIDDEN = 3  # the text rendering mode that draws nothing
FORMS_DEEP = 8  # forms inside forms that are followed; pdfplumber alone finds a hidden character further down (APART)
UNREADABLE = 'the page could not be read'
OTHER_SIZE = 'the soft hyphen has another size than the text before it'
APART = 'the characters of the page could not be told apart'
SAME = 0.01  # points: a hyphen's edges before and after, on a page where nothing else was rewritten
WAY = 'soft_hyphen_font'
NEAR = 1.5  # points: a mark the input had is the same one when its character stands there still
PAINTS = contentops.PAINT | {'sh', 'Do', 'INLINE IMAGE'}
Path = tuple[str, ...]


# ------------------------------------------------------------------ the tags of joined words
NOT_WORDS = ('mid_line', 'same_line_next', 'not_line_end')  # reasons of a hyphen that breaks no word at a line end


def hyphen_section(log: dict[str, Any], mismatches: Callable[[list], list]) -> dict[str, Any] | None:
    """#176 (line-end hyphens, checklist 3.3): every Span apply.py wrote over a word broken at a line end is in the tree,
    carries the joined word as its spoken text, holds exactly the pair's runs (its own, and the publisher's hyphen Span as
    its one child), sits under the halves' element (or a language Span there, case B), and its spoken text passes sponsor
    rule 1 against its characters. Plus the checklist's count: the line-end words before and after, left by reason."""
    if not log:
        return None
    written = log.get('written') or []
    mism = mismatches(written)
    left = dict(log.get('left') or {})
    not_words = {k: left.pop(k) for k in NOT_WORDS if k in left}
    refused = dict(log.get('refused') or {})
    words = (log.get('line_end') or 0) - sum(not_words.values())
    joined = len(written) - len(mism)
    return {
        'written': len(written),
        'all_match': not mism,
        'mismatches': len(mism),
        'mismatch_examples': mism[:20],
        'line_end_words': words,
        'joined': joined,
        'left': words - joined,
        'left_by_reason': {**left, **{f'refused: {k}': v for k, v in refused.items()}},
        'not_line_end_words': not_words,
        'off': bool(log.get('off')),
    }


HYPHEN_SPACE = re.compile(f'[{re.escape("".join(hyphens.HYPH_ANY))}]\\s')
MAY_BE_REAL = (noroomwords.LINE_SPACING, noroomwords.LETTER_SPACING)


def _compound(record: dict[str, Any]) -> bool:
    """A compound whose hyphen has a space after it ("thirty- one"). A word that is split elsewhere ("well-kn own") may hold a hyphen too."""
    if record.get('unmarked'):
        return bool(HYPHEN_SPACE.search(record.get('text') or ''))
    return any(h in (record.get('spoken') or '') for h in hyphens.HYPH_ANY)


def split_section(log: dict[str, Any], mismatches: Callable[[list], list]) -> dict[str, Any] | None:
    """#177 (words split inside a line): every Span apply.py wrote over a word drawn with a space inside it, one the publisher
    marked or one that takes no room, is in the tree, carries the joined word, holds exactly its runs, and passes sponsor rule 1;
    plus the count before and after: the words found, joined, and left by reason, the compounds among them ("thirty- one"), and
    every marked space by pattern (apply.py's SW_MARKS). Words whose narrow spaces may be real ones aren't words found: they have a
    count of their own (may_be_real_spaces), so the reasons add up to the words left."""
    if not log:
        return None
    written = log.get('written') or []
    mism = mismatches(written)
    wrong = collections.Counter((x['page'], x['word']) for x in mism)
    compounds = 0
    for record in written:
        word = (record['page'], record['text'])
        if wrong[word]:
            wrong[word] -= 1
        else:
            compounds += _compound(record)
    left = dict(log.get('left') or {})
    may_be_real = {k: left.pop(k) for k in MAY_BE_REAL if k in left}
    refused = dict(log.get('refused') or {})
    joined = len(written) - len(mism)
    return {
        'written': len(written),
        'all_match': not mism,
        'mismatches': len(mism),
        'mismatch_examples': mism[:20],
        'words': log.get('found') or 0,
        'joined': joined,
        'left': (log.get('found') or 0) - joined,
        'compounds': compounds,
        'marks': dict(log.get('marks') or {}),
        'left_by_reason': {**left, **{f'refused: {k}': v for k, v in refused.items()}},
        **({'words_unmarked': log['found_unmarked']} if log.get('found_unmarked') else {}),
        **(
            {'words_both': log['found_both']} if log.get('found_both') else {}
        ),  # among words_unmarked, with a marked space too
        **({'may_be_real_spaces': may_be_real} if may_be_real else {}),
        'off': bool(log.get('off')),
    }


def with_tags_around(section: dict[str, Any], under: list[dict[str, Any]]) -> dict[str, Any]:
    """split_section's result with the joined words that sit inside a tag with a spoken or alt text of its own, which is read instead of
    them. under: those words, from verify.py's walk up the finished tag tree. They don't count as joined; one that doesn't match its word
    either was taken out already."""
    known = {(x['page'], str(x['word'])[:60]) for x in section['mismatch_examples']}
    lost = min(section['joined'], sum((x['page'], x['text']) not in known for x in under))
    return {
        **section,
        'under_spoken_text': len(under),
        **({'under_spoken_text_examples': under[:20], 'all_match': False} if under else {}),
        'joined': section['joined'] - lost,
        'left': section['left'] + lost,
    }


# ------------------------------------------------------------------ the marks in a page's content
class Mark:
    """One marked content that gives spoken text, as the content stream has it."""

    def __init__(self, number: int, path: Path, tag: str, raw: bytes, text: str) -> None:
        self.number = number  # which spoken text of the page it is, from 1, as lib/plumb_fix counts them
        self.path = path  # the names of the forms down to its stream; () for the page's own content
        self.tag, self.raw, self.text = tag, raw, text
        self.run: tuple[Path, int] | None = None  # the marked content with a number that it stands in
        self.index = 0  # among the soft hyphens of its stream and number
        self.codes: int | None = 0  # characters drawn in it; None: a font whose codes can't be counted
        self.modes: set[int] = set()  # the text rendering modes they are drawn in
        self.numbered = False  # it has an MCID of its own
        self.nested = False  # it stands inside other spoken text
        self.decoration = False
        self.more = False  # it holds other marked content, or something other than text

    @property
    def soft(self) -> bool:
        """It says U+00AD, however that is written: the bare byte AD means nothing in a PDF text string, and is counted too."""
        return self.text == SOFT or self.raw == SOFT.encode('latin-1')


class Hidden:
    """One character of the hidden soft-hyphen font, as the content stream draws it."""

    soft = True

    def __init__(self, number: int, path: Path, code: int, font: pikepdf.Object) -> None:
        self.number = number  # which character of the family it is on the page, from 0, as pdfplumber gives them
        self.path, self.code, self.font = path, code, font
        self.run: tuple[Path, int] | None = None  # the marked content with a number that it stands in
        self.index = 0  # among the soft hyphens of its stream and number
        self.mode = 0
        self.alone = False  # its operator draws nothing else
        self.restored = False  # the font used before it is set again right after it
        self.sized = False  # it is as large as the text before it
        self.spoken = self.decoration = False


class _Reader:
    """A page's spoken texts and hidden soft hyphens in the order they are drawn, and the forms it draws."""

    def __init__(self, page: pikepdf.Page) -> None:
        self.marks: list[Mark] = []
        self.hidden: list[Hidden] = []
        self.waiting: tuple[Hidden, Any] | None = (
            None  # the last one, until the next instruction: is this font set again?
        )
        self.forms: dict[Path, tuple[int, int]] = {}  # names from the page down -> the form's number in this file
        self.draws: collections.Counter[tuple[int, int]] = collections.Counter()
        self.soft: collections.Counter[tuple[Path, int | None]] = collections.Counter()
        self.open: list[tuple[tuple[Path, int] | None, bool, Mark | None]] = []  # (run, decoration, spoken text)
        self.family: dict[tuple[int, int], bool] = {}  # a font's object number -> it is a hidden soft-hyphen font
        self.walk(page, tagfix.inherited(page, '/Resources'), (), None, 0)

    def begin(self, operands: Any, op: str, res: Any, path: Path) -> None:
        props = tagfix.bdc_props(operands, res) if op == 'BDC' else None
        props = {} if props is None else props
        tag = str(operands[0]) if len(operands) else ''
        run = (path, int(props['/MCID'])) if '/MCID' in props else None
        for _run, _decoration, mark in self.open:
            if mark is not None:
                mark.more = True
        spoken = props.get('/ActualText')
        mark = None
        if isinstance(spoken, pikepdf.String):
            mark = Mark(len(self.marks) + 1, path, tag, bytes(spoken), str(spoken))
            mark.numbered = run is not None
            mark.nested = any(m is not None for _r, _d, m in self.open)
            mark.decoration = tag == '/Artifact' or any(d for _r, d, _m in self.open)
            mark.run = run or next((r for r, _d, _m in reversed(self.open) if r is not None), None)
            if mark.soft:
                mark.index = self._next(path, mark.run)
            self.marks.append(mark)
        self.open.append((run, tag == '/Artifact', mark))

    def _next(self, path: Path, run: tuple[Path, int] | None) -> int:
        """The number of the next soft hyphen of this stream and marked content."""
        place = (path, run[1] if run else None)
        self.soft[place] += 1
        return self.soft[place] - 1

    def draw(self, operands: Any, op: str, path: Path, state: tuple[Any, int], now: Any, was: Any) -> None:
        """An operator that draws in the hidden font. now, was: the operands that set it, and those of the font before it."""
        codes = lineendfont.codes_shown(operands, op)
        for code in codes:
            found = Hidden(len(self.hidden), path, code, state[0])
            found.run = next((r for r, _d, _m in reversed(self.open) if r is not None), None)
            found.index, found.mode = self._next(path, found.run), state[1]
            found.alone = len(codes) == 1 and op in ('Tj', 'TJ')
            found.sized = None not in (now, was) and now[1] == was[1]
            found.spoken = any(mark is not None for _r, _d, mark in self.open)
            found.decoration = any(decoration for _r, decoration, _m in self.open)
            self.hidden.append(found)
            self.waiting = (found, was)

    def show(self, operands: Any, op: str, font: Any, mode: int) -> None:
        marks = [m for _r, _d, m in self.open if m is not None]
        if not marks:
            return
        strings = [x for x in operands[0] if isinstance(x, pikepdf.String)] if op == 'TJ' else [operands[-1]]
        size = sum(len(bytes(x)) for x in strings)
        try:
            codes = size // mcsplit.code_bytes(font)
        except mcsplit.Refuse:
            codes = None
        for mark in marks:
            mark.codes = None if codes is None or mark.codes is None else mark.codes + codes
            if size:
                mark.modes.add(mode)

    def walk(self, stream: Any, res: Any, path: Path, font: Any, mode: int) -> None:
        fonts, drawn = (res or {}).get('/Font') or {}, (res or {}).get('/XObject') or {}
        saved, base = [], len(self.open)
        set_by = was = None  # the operands of the last Tf, and of the one before it
        for operands, operator in pikepdf.parse_content_stream(stream, contentops.FILTER):
            op = str(operator)
            if self.waiting is not None:
                found, before = self.waiting
                found.restored = op == 'Tf' and before is not None and _font_set(operands) == before
                self.waiting = None
            if op in ('BDC', 'BMC'):
                self.begin(operands, op, res, path)
            elif op == 'EMC':
                if len(self.open) > base:
                    self.open.pop()
            elif op == 'q':
                saved.append((font, mode))
            elif op == 'Q':
                if saved:
                    font, mode = saved.pop()
            elif op == 'Tf':
                font = fonts.get(operands[0])
                was, set_by = set_by, _font_set(operands)
            elif op == 'Tr':
                mode = int(operands[0])
            elif op in contentops.SHOW:
                self.show(operands, op, font, mode)
                if self.in_hidden_font(font):
                    self.draw(operands, op, path, (font, mode), set_by, was)
            elif op in PAINTS:
                for _run, _decoration, mark in self.open:
                    if mark is not None:
                        mark.more = True
                form = drawn.get(operands[0]) if op == 'Do' else None
                if form is not None and str(form.get('/Subtype')) == '/Form' and len(path) < FORMS_DEEP:
                    inner = (*path, str(operands[0]))
                    self.forms[inner] = form.objgen
                    self.draws[form.objgen] += 1
                    self.walk(form, form.get('/Resources') or res, inner, font, mode)
        del self.open[base:]

    def in_hidden_font(self, font: Any) -> bool:
        if font is None or font.objgen == (0, 0):
            return lineendfont.family_font(font)
        if font.objgen not in self.family:
            self.family[font.objgen] = lineendfont.family_font(font)
        return self.family[font.objgen]

    def paths(self, number: str) -> list[Path]:
        """Where the page draws the form with this number ("N G")."""
        return [path for path, (n, g) in self.forms.items() if f'{n} {g}' == number]


def _font_set(operands: Any) -> tuple[str, float]:
    return str(operands[0]), float(operands[1])


def _content(page: pikepdf.Page) -> bytes:
    contents = page.obj.get('/Contents')
    if contents is None:
        return b''
    if isinstance(contents, pikepdf.Array):
        return b'\n'.join(x.read_bytes() for x in contents)
    return contents.read_bytes()


def spoken_texts(page: pikepdf.Page, known: dict[tuple[int, int], int]) -> int:
    """How often the page's content and the forms it can draw name a spoken text: a quick look at the bytes, to leave a page alone.
    known: each form's own count, kept from page to page."""
    count, seen = _content(page).count(b'/ActualText'), set()
    todo = [(tagfix.inherited(page, '/Resources'), 0)]
    while todo:
        res, depth = todo.pop()
        named = ((res or {}).get('/Properties') or {}).values()
        count += sum(isinstance(p, pikepdf.Dictionary) and '/ActualText' in p for p in named)
        for form in ((res or {}).get('/XObject') or {}).values():
            if not isinstance(form, pikepdf.Stream) or str(form.get('/Subtype')) != '/Form' or form.objgen in seen:
                continue
            seen.add(form.objgen)
            if form.objgen not in known:
                known[form.objgen] = form.read_bytes().count(b'/ActualText')
            count += known[form.objgen]
            if '/Resources' in form and depth < FORMS_DEEP:
                todo.append((form.Resources, depth + 1))
    return count


# ------------------------------------------------------------------ one mark, held against the page's characters
def _plain(text: str) -> str:
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).casefold()


def _at_line_end(hyphen: dict[str, Any], after: dict[str, Any] | None, chars: Iterable[dict[str, Any]]) -> bool:
    """Nothing is printed to the hyphen's right within one em on its line, and the text goes on lower on the page."""
    em = max(float(hyphen.get('size') or 0), float(hyphen['bottom']) - float(hyphen['top']), 1.0)
    middle = (hyphen['top'] + hyphen['bottom']) / 2
    if after is None or after['top'] - hyphen['top'] <= em / 2:
        return False
    return not any(
        c is not hyphen
        and c['text'].strip()
        and c.get('tag') != 'Artifact'
        and abs((c['top'] + c['bottom']) / 2 - middle) <= em / 2
        and c['x1'] > hyphen['x1'] + 0.5
        and c['x0'] - hyphen['x1'] < em
        for c in chars
    )


def _words_beside(hyphen: dict[str, Any], chars: list[dict[str, Any]]) -> tuple[str, str, dict[str, Any] | None]:
    """The tagged text right before the hyphen and right after it, without spaces, and the first character after it."""
    read = [c for c in chars if c is hyphen or (c.get('mcid') is not None and c['text'].strip())]
    at = next(i for i, c in enumerate(read) if c is hyphen)
    before = ''.join(c['text'] for c in read[max(0, at - 80) : at])
    after = ''.join(c['text'] for c in read[at + 1 : at + 81])
    return _plain(before), hyphens.LEAD.sub('', _plain(after)), read[at + 1] if at + 1 < len(read) else None


def mark_problem(mark: Mark, own: list[dict[str, Any]], chars: list[dict[str, Any]], row: dict[str, Any]) -> str | None:
    """What is wrong with a mark that the log names, in words, or None. own: the page's characters under the mark."""
    if mark.raw != SOFT_BYTES:
        return 'the soft hyphen is written in a way that reading programs do not understand'
    if mark.tag != '/Span' or mark.numbered:
        return 'the mark is not a plain Span'
    if mark.decoration:
        return 'the hyphen is marked as decoration'
    if mark.nested:
        return 'the mark is inside other spoken text'
    if mark.more:
        return 'the mark holds more than the hyphen'
    if mark.codes != 1 or len(own) != 1:
        return 'the mark does not hold exactly one character'
    hyphen = own[0]
    if hyphen['text'] not in tuple(hyphens.HY):
        return 'the marked character is not a hyphen'
    if hyphen['text'] != row.get('hyphen'):
        return 'the marked hyphen is another character than the one recorded'
    if mark.modes != {HIDDEN}:
        return 'the marked hyphen is not hidden OCR text'
    return _place_problem(hyphen, chars, row)


Fonts = dict[Any, Any]  # lib/lineendfont.facts_of: what the hidden fonts of a PDF hold


def _set_problem(found: Hidden) -> str | None:
    """What is wrong with the way a character of the hidden font is set into the page's content."""
    if found.decoration:
        return 'the hyphen is marked as decoration'
    if found.spoken:
        return 'the soft hyphen is inside other spoken text'
    if not found.alone or not found.restored:
        return 'the soft hyphen is not drawn by itself'
    return None


def _look_problem(found: Hidden, hyphen: dict[str, Any], width: float | None, fonts: Fonts) -> str | None:
    """What is wrong with its font, with what it says, or with how it is drawn. width: the recorded one."""
    if why := lineendfont.font_problem(found.font, found.code, width, fonts):
        return why
    if hyphen['text'] != SOFT:
        return 'its hidden character does not say soft hyphen'
    if found.mode != HIDDEN:
        return 'the marked hyphen is not hidden OCR text'
    return None


def hidden_problem(
    found: Hidden,
    hyphen: dict[str, Any],
    chars: list[dict[str, Any]],
    row: dict[str, Any],
    was: list[dict[str, Any]] | None,
    fonts: Fonts,
) -> str | None:
    """What is wrong with a character of the hidden font that the log names, in words, or None. hyphen: the same character as pdfplumber gives
    it. was: the page's characters in the input, None where its OCR text was corrected: the words then stand elsewhere, and the
    comparison of the page's text tells whether a hyphen stood there."""
    width = row.get('width')
    if row.get('way') != WAY or type(row.get('code')) is not int or type(width) not in (int, float):
        return 'the record does not say how the hyphen was replaced'
    if why := _set_problem(found):
        return why
    if lineendfont.hyphen_of(found.code) != row.get('hyphen'):
        return 'the hyphen it stands for is another character than the one recorded'
    if found.code != row['code'] or str(found.font.get('/BaseFont')).lstrip('/') != row.get('font'):
        return 'the soft hyphen is another character than the one recorded'
    if why := _look_problem(found, hyphen, width, fonts):
        return why
    if was is not None and not _stood_there(hyphen, row, was):
        return 'the original has no such hyphen there'
    if not found.sized:
        return OTHER_SIZE
    return _place_problem(hyphen, chars, row)


def kept_problem(found: Hidden, hyphen: dict[str, Any], chars: list[dict[str, Any]], fonts: Fonts) -> str | None:
    """The same for one that the input had already. No record of this run names it, so it has to be right by itself."""
    if why := _set_problem(found):
        return why
    if lineendfont.hyphen_of(found.code) is None:
        return 'it stands for no hyphen'
    if why := _look_problem(found, hyphen, None, fonts):
        return why
    if not found.sized:
        return OTHER_SIZE
    if found.run is None or hyphen.get('mcid') is None:
        return 'its text is not in the tag tree'
    if not hyphen.get('upright', True):
        return 'the marked hyphen is in rotated text'
    before, after, following = _words_beside(hyphen, chars)
    if not before or not after or not _at_line_end(hyphen, following, chars):
        return 'the marked hyphen is not at the end of a line'
    return None


def _stood_there(hyphen: dict[str, Any], row: dict[str, Any], was: list[dict[str, Any]]) -> bool:
    """The input draws the recorded hyphen at the very place where the soft hyphen stands now, just as wide."""
    edges = ('x0', 'x1', 'top', 'bottom')
    return any(c['text'] == row['hyphen'] and all(abs(c[k] - hyphen[k]) <= SAME for k in edges) for c in was)


def _place_problem(hyphen: dict[str, Any], chars: list[dict[str, Any]], row: dict[str, Any]) -> str | None:
    """Whether it is the hyphen at the line end that the log names: None, or what is wrong."""
    if not hyphen.get('upright', True):
        return 'the marked hyphen is in rotated text'
    before, after, following = _words_beside(hyphen, chars)
    if not _at_line_end(hyphen, following, chars):
        return 'the marked hyphen is not at the end of a line'
    first, second = _plain(str(row.get('a') or '')), hyphens.LEAD.sub('', _plain(str(row.get('b') or '')))
    if not first or not second or not before.endswith(first) or not after.startswith(second):
        return 'the marked hyphen stands between other words than those recorded'
    if not _is_the_recorded_one(hyphen, chars, row):
        return 'the marked hyphen is another one than the one recorded'
    return None


def _is_the_recorded_one(hyphen: dict[str, Any], chars: list[dict[str, Any]], row: dict[str, Any]) -> bool:
    """Whether it is the character that the log names, by its place among those of its marked content and by where it stands."""
    run = [c for c in chars if (c.get('mcs'), c.get('mcid')) == (hyphen.get('mcs'), hyphen.get('mcid'))]
    place, at = next(i for i, c in enumerate(run) if c is hyphen), row.get('at')
    if type(row.get('char')) is not int or not isinstance(at, list) or len(at) != 2:
        return False
    return place == row['char'] and all(abs(was - hyphen[edge]) <= NEAR for was, edge in zip(at, ('x0', 'top')))


# ------------------------------------------------------------------ one page
Place = tuple[float, ...] | None  # x0, top and, in the hidden font, the width and the code


def _own_chars(chars: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    out = collections.defaultdict(list)
    for c in chars:
        if c.get('spoken'):
            out[c['spoken'][0]].append(c)
    return out


def _hidden_places(hidden: list[Hidden], chars: list[dict[str, Any]]) -> list[Place]:
    """Where each character of the hidden font stands, how wide it is there, and its code."""
    return [(c['x0'], c['top'], c['x1'] - c['x0'], h.code) for h, c in zip(hidden, chars)]


def _same_place(a: Place, b: Place) -> bool:
    if a is None or b is None:
        return a is b
    return all(abs(x - y) <= off for x, y, off in zip(a, b, (NEAR, NEAR, SAME, 0)))


def _hidden_chars(hidden: list[Hidden], chars: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """pdfplumber's character for each character of the hidden font, or None when the two readings of the page don't fit."""
    own = [c for c in chars if lineendfont.in_family(c.get('fontname'))]
    return own if len(own) == len(hidden) else None


def _places(marks: list[Mark], own: dict[int, list[dict[str, Any]]]) -> list[Place]:
    """Where each mark's character stands; None for a mark without one, or inside other spoken text."""
    return [(own[m.number][0]['x0'], own[m.number][0]['top']) if own.get(m.number) else None for m in marks]


def _unpaired(before: list[Place], after: list[Place]) -> tuple[int, list[int]]:
    """(how many of the input are gone, which of the result are new, by their number): each is paired with one at the same place."""
    left, new = list(before), []
    for number, place in enumerate(after):
        same = next((i for i, was in enumerate(left) if _same_place(place, was)), None)
        if same is None:
            new.append(number)
        else:
            left.pop(same)
    return len(left), new


def _find(row: dict[str, Any], before: _Reader, after: _Reader) -> tuple[Mark | Hidden | None, str | None]:
    """The mark or the hidden character that a row of the log names, or why it isn't there."""
    stream = str(row.get('stream'))
    paths = [()] if stream == 'page' else before.paths(stream)
    if len(paths) != 1 or (paths[0] and paths[0] not in after.forms):
        return None, 'the text it belongs to was not found on the page'
    if paths[0] and after.draws[after.forms[paths[0]]] != 1:
        return None, 'its text is drawn more than once'
    for mark in after.hidden if 'way' in row else after.marks:
        if mark.soft and mark.path == paths[0] and mark.run and mark.run[1] == row.get('mcid'):
            if mark.index == row.get('op_index'):
                return mark, None
    return None, 'no soft hyphen stands there' if 'way' in row else 'no soft hyphen is marked there'


class LineEnd(NamedTuple):
    """One character of the hidden font that was proven: where lib/verifypages.py finds it among the characters of the result."""

    stream: (
        int | None
    )  # the form's object number in the finished PDF (lib/plumb_fix's `mcs`), None for the page's own content
    mcid: int
    char: int  # its place among the characters of that marked content
    at: tuple[float, float]
    hyphen: str  # what the page prints


NONE_THERE = {'marks': 0, 'hidden': 0}


class Files(NamedTuple):
    """The input and the finished PDF as they are read, each with what is known of its forms and fonts already."""

    pdfs: tuple[pikepdf.Pdf, pikepdf.Pdf]
    texts: tuple[Any, Any]  # pdfplumber's
    known: tuple[dict, dict]
    without: tuple[set, set]  # resources that name no hidden font
    fonts: Fonts  # the finished PDF's


def _check_page(files: Files, pno: int, rows: list[dict[str, Any]], quick: bool, corrected: bool) -> dict[str, Any]:
    """{'before', 'after': soft hyphens there, the marks and the characters of the hidden font; 'rows': [(why or None, form number or None, MCID,
    LineEnd or None)]; 'kept': the same, without the last, of each hidden character that the input had already; 'gone', 'new': the same two
    counts of those nobody recorded; 'apart': the hidden characters of a file can't be told apart; 'forms': draws of the forms that hold one}.
    quick: a page that the log doesn't name is left alone when as many spoken texts are named as before and no hidden font is. corrected: its
    OCR text was."""
    was, now = (pdf.pages[pno - 1] for pdf in files.pdfs)
    result = {'before': NONE_THERE, 'after': NONE_THERE, 'gone': NONE_THERE, 'new': NONE_THERE, 'forms': {}}
    result |= {'rows': [], 'kept': [], 'apart': False}
    near = any(
        [
            lineendfont.fonts_near(tagfix.inherited(page, '/Resources'), without)
            for page, without in zip((was, now), files.without)
        ]
    )
    if not rows and not near:
        counts = spoken_texts(was, files.known[0]), spoken_texts(now, files.known[1])
        if counts == (0, 0) or (quick and counts[0] == counts[1]):
            return result
    before, after = _Reader(was), _Reader(now)
    soft_before, soft_after = [m for m in before.marks if m.soft], [m for m in after.marks if m.soft]
    result['before'] = {'marks': len(soft_before), 'hidden': len(before.hidden)}
    result['after'] = {'marks': len(soft_after), 'hidden': len(after.hidden)}
    named = {after.forms[m.path] for m in (*soft_after, *after.hidden) if m.path}
    result['forms'] = {form: after.draws[form] for form in named}
    if not (rows or near or soft_before or soft_after):
        return result
    old_chars, chars = (text.pages[pno - 1].chars for text in files.texts)
    own = _own_chars(chars)
    old_hidden, hidden = _hidden_chars(before.hidden, old_chars), _hidden_chars(after.hidden, chars)
    result['apart'] = old_hidden is None or hidden is None
    taken: set[Mark | Hidden] = set()
    for row in rows:
        mark, why = _find(row, before, after)
        if mark in taken:
            mark, why = None, 'the record names this mark twice'
        proven = None
        if mark is not None:
            taken.add(mark)
            if isinstance(mark, Mark):
                why = mark_problem(mark, own.get(mark.number, []), chars, row)
            elif hidden is None:
                why = APART
            else:
                hyphen = hidden[mark.number]
                why = hidden_problem(mark, hyphen, chars, row, None if corrected else old_chars, files.fonts)
                proven = None if why else _line_end(hyphen, row)
        result['rows'].append((why, _form_of(mark, after), row.get('mcid'), proven))
    gone, new = _unpaired(
        _places(soft_before, _own_chars(old_chars)), _places([m for m in soft_after if m not in taken], own)
    )
    lost, more = 0, []
    if not result['apart']:
        rest = [h for h in after.hidden if h not in taken]
        stand = [hidden[h.number] for h in rest]
        lost, more = _unpaired(_hidden_places(before.hidden, old_hidden), _hidden_places(rest, stand))
        result['kept'] = [
            (kept_problem(h, c, chars, files.fonts), _form_of(h, after), h.run and h.run[1])
            for number, (h, c) in enumerate(zip(rest, stand))
            if number not in more
        ]
    result['gone'], result['new'] = {'marks': gone, 'hidden': lost}, {'marks': len(new), 'hidden': len(more)}
    for text in files.texts:
        text.pages[pno - 1].close()
    return result


def _form_of(mark: Mark | Hidden | None, reader: _Reader) -> tuple[int, int] | None:
    """The number of the form that holds the marked content it stands in, None for the page's own content."""
    return reader.forms[mark.run[0]] if mark is not None and mark.run and mark.run[0] else None


def _line_end(hyphen: dict[str, Any], row: dict[str, Any]) -> LineEnd:
    return LineEnd(hyphen.get('mcs'), hyphen['mcid'], row['char'], (hyphen['x0'], hyphen['top']), row['hyphen'])


@contextlib.contextmanager
def page_marks(
    before: str, after: str, rows: dict[int, list[dict[str, Any]]], quick: bool, corrected: frozenset[int] = frozenset()
) -> Iterator[Callable[[int], dict[str, Any] | None]]:
    """For lib/pagework.each. A page that can't be read gives None."""
    with (
        pikepdf.open(before) as was,
        pikepdf.open(after) as now,
        pdfplumber.open(before) as was_text,
        pdfplumber.open(after) as now_text,
    ):
        files = Files((was, now), (was_text, now_text), ({}, {}), (set(), set()), {})

        def one(pno: int) -> dict[str, Any] | None:
            try:
                return _check_page(files, pno, rows.get(pno, []), quick, pno in corrected)
            except Exception as e:
                print(f'soft hyphens, page {pno}: {type(e).__name__}: {e}'[:300], file=sys.stderr, flush=True)
                return None

        yield one


# ------------------------------------------------------------------ the whole book
def _tree_problem(element: Any) -> str | None:
    """Why a mark isn't read from the tag over its text: no tag, or one with a text of its own that is read instead."""
    if element is None:
        return 'its text is not in the tag tree'
    for _ in range(300):
        if not isinstance(element, pikepdf.Dictionary) or '/S' not in element:
            return None
        if any(key in element for key in ('/ActualText', '/Alt', '/E')):
            return 'a tag around it has spoken text or alt text of its own'
        element = element.get('/P')
    return None


def _problem(row: dict[str, Any], why: str) -> dict[str, Any]:
    kept = {k: row.get(k) for k in ('page', 'stream', 'mcid', 'op_index')} | {k: row[k] for k in ('way',) if k in row}
    kept['page'] = kept['page'] if type(kept['page']) is int else None
    return {**kept, 'word': f'{row.get("a") or ""}{row.get("hyphen") or ""}{row.get("b") or ""}', 'why': why}


def _rows_by_page(written: list[dict[str, Any]], pages: int) -> tuple[dict[int, list], list[dict[str, Any]]]:
    rows, problems = collections.defaultdict(list), []
    for row in written:
        page = row.get('page')
        if type(page) is int and 1 <= page <= pages:
            rows[page].append(row)
        else:
            problems.append(_problem(row, 'the PDF has no such page'))
    return dict(rows), problems


def _unproven(problems: Iterable[dict[str, Any]], pages: int) -> set[int]:
    """The pages that these problems leave without a proof of their hidden characters: a problem's own page, and every page when it names none or one
    that the PDF doesn't have. A problem with an older run's mark (it has a page and no `way`) leaves none."""
    out: set[int] = set()
    for problem in problems:
        page = problem.get('page')
        if page is not None and 'way' not in problem and problem.get('why') != UNREADABLE:
            continue
        out |= {page} if page in range(1, pages + 1) else set(range(1, pages + 1))
    return out


class Scan(NamedTuple):
    """What read_scan found. good: (row, form number or None, MCID, LineEnd or None) of each record that is right by itself. kept: (page, form
    number or None, MCID) of each hidden character that the input had already and that is right by itself."""

    log: dict[str, Any]
    problems: list[dict[str, Any]]
    good: list[tuple[dict[str, Any], Any, Any, LineEnd | None]]
    kept: list[tuple[int, Any, Any]]
    pages: int
    totals: dict[str, dict[str, int]]  # 'before' and 'after': how many marks and hidden characters there are
    pdf_sha256: str | None  # the finished PDF that was read, when it holds a character of the hidden font

    def line_ends(self) -> dict[int, list[LineEnd]]:
        """Page -> its proven characters of the hidden font. The comparison of the page's text takes these, and no other, for the printed hyphen.
        A page where anything failed has none."""
        out, unproven = collections.defaultdict(list), _unproven(self.problems, self.pages)
        for row, _form, _mcid, proven in self.good:
            if proven is not None and row['page'] not in unproven:
                out[row['page']].append(proven)
        return dict(out)


DRAWN_AGAIN = 'its text is drawn more than once'
GONE = {
    'marks': 'a soft hyphen that the original marks is gone',
    'hidden': 'a soft hyphen that the original has in the hidden font is gone',
}
NEW = {
    'marks': 'a soft hyphen is marked that is not in the record',
    'hidden': 'a soft hyphen in the hidden font is not in the record',
}


def _page_counts(*paths: str) -> list[int]:
    counts = []
    for path in paths:
        with pikepdf.open(path) as pdf:
            counts.append(len(pdf.pages))
    return counts


def read_scan(before: str, after: str, log: dict[str, Any], pages: int, corrected: Iterable[int] = ()) -> Scan | None:
    """The soft hyphens on scanned pages, found again in the finished PDF: everything but the tags over them (scan_section). None when the log
    names none and no page of either PDF has a hidden font for them.

    before, after: the PDFs. corrected: the pages whose OCR text was rewritten, by apply.py's log."""
    written = log.get('written') or []
    logged = written or log.get('marked') or log.get('found')
    if not logged and not lineendfont.used_in(before) and not lineendfont.used_in(after):
        return None
    rows, problems = _rows_by_page(written, pages)
    if (log.get('marked') or 0) != len(written):
        problems.append(_problem({}, 'the record counts more or fewer marks than it lists'))
    if _page_counts(before, after) != [pages, pages]:
        problems.append(_problem({}, 'the PDF has more or fewer pages than the original'))
    totals, draws = {'before': collections.Counter(), 'after': collections.Counter()}, collections.Counter()
    right, kept, numbers = [], [], range(1, pages + 1)
    asked = (before, after, rows, not written, frozenset(corrected))
    for pno, got in zip(numbers, pagework.each(page_marks, asked, numbers)):
        here = {'page': pno, 'way': WAY}
        if got is None:
            problems += [_problem(row, UNREADABLE) for row in rows.get(pno) or [here]]
            continue
        for when, counts in totals.items():
            counts.update(got[when])
        draws.update(got['forms'])
        for row, (why, *found) in zip(rows.get(pno, []), got['rows']):
            if why:
                problems.append(_problem(row, why))
            else:
                right.append((row, *found))
        for why, form, mcid in got['kept']:
            if why:
                problems.append(_problem({**here, 'mcid': mcid}, why))
            else:
                kept.append((pno, form, mcid))
        if got['apart']:
            problems.append(_problem(here, APART))
        for kind, place in (('marks', {'page': pno}), ('hidden', here)):
            problems += [_problem(place, GONE[kind])] * got['gone'][kind]
            problems += [_problem(place, NEW[kind])] * got['new'][kind]
    again = {form for form, count in draws.items() if count > 1}
    problems += [_problem(x[0], DRAWN_AGAIN) for x in right if x[1] in again]
    problems += [_problem({'page': x[0], 'way': WAY, 'mcid': x[2]}, DRAWN_AGAIN) for x in kept if x[1] in again]
    good, kept = ([x for x in found if x[1] not in again] for found in (right, kept))
    sha = lineendfont.sha256_file(after) if totals['after']['hidden'] else None
    return Scan(log, problems, good, kept, pages, {k: dict(v) for k, v in totals.items()}, sha)


def scan_section(
    before: str,
    after: str,
    log: dict[str, Any],
    pages: int,
    tag_over: Callable[[int, tuple[int, int] | None, int], Any],
    under_spoken_text: int = 0,
    scan: Scan | None = None,
) -> dict[str, Any] | None:
    """The soft hyphens that apply.py put on scanned pages, found again in the finished PDF. None when there is nothing to say of them.

    before, after: the PDFs. tag_over(page, form number or None, MCID): the tag that holds this text in the finished PDF, or None.
    under_spoken_text: verify.py's count of tags written inside text that has its own spoken text. scan: read_scan's answer, when it was asked."""
    scan = scan or read_scan(before, after, log, pages)
    if scan is None:
        return None
    written, problems, verified = log.get('written') or [], list(scan.problems), 0
    counted: collections.Counter[str] = collections.Counter()
    for row, form, mcid, _proven in scan.good:
        if why := _tree_problem(tag_over(row['page'], form, mcid)):
            problems.append(_problem(row, why))
            continue
        verified += 1
        if row.get('counted') and row['counted'] not in NOT_WORDS:
            counted[row['counted']] += 1
    for page, form, mcid in scan.kept:
        if why := _tree_problem(tag_over(page, form, mcid)):
            problems.append(_problem({'page': page, 'way': WAY, 'mcid': mcid}, why))
    in_font = sum(row.get('way') == WAY for row in written)
    new = {'marks': len(written) - in_font, 'hidden': in_font}
    was, now = ({k: scan.totals[when].get(k, 0) for k in new} for when in ('before', 'after'))
    for kind, way in (('marks', {}), ('hidden', {'way': WAY})):
        told = any(('way' in p) == bool(way) or p['page'] is None for p in problems)
        if now[kind] != was[kind] + new[kind] and not told:
            problems.append(_problem(way, 'the PDF has more or fewer marked soft hyphens than it should'))
    unproven = _unproven(problems, scan.pages)
    problems.sort(key=lambda p: (p['page'] is None, p['page'] or 0))
    return {
        'found': log.get('found') or 0,
        'marked': len(written),
        'verified': verified,
        'counted_as_left': dict(counted),  # those of them that hyphen_section counts too, by its reason
        'all_match': not problems and not under_spoken_text,
        'mismatches': len(problems),
        'problems': problems,  # all of them: with the record's list of marks, each mark's own result
        **({'unproven_pages': sorted(unproven)} if unproven else {}),  # changed_text
        'soft_hyphens': {
            'original': sum(was.values()),
            'result': sum(now.values()),
            'expected': sum(was.values()) + len(written),
        },
        # those of them that are characters of the hidden font; the others are marks with a spoken text of their own
        **(
            {'in_font': {'original': was['hidden'], 'result': now['hidden']}}
            if was['hidden'] or now['hidden'] or in_font
            else {}
        ),
        **({'pdf_sha256': scan.pdf_sha256} if scan.pdf_sha256 else {}),  # lib/lineendfont.proven
        'under_spoken_text': under_spoken_text,
        'left_by_reason': dict(log.get('left') or {}),
    }


def changed_text(pages: list[int], section: dict[str, Any] | None) -> list[int]:
    """The pages whose text changed, and those without a proof of their soft hyphens in the hidden font: such a character stands for one of the
    page, so the page's text isn't proven either."""
    return sorted({*pages, *((section or {}).get('unproven_pages') or [])})
