"""verifyhyphens.py: verify.py's checks of the words broken by a hyphen at a line end and of those split inside a line.

    hyphen_section(log, mismatches)      the joined line-end pairs (#176, checklist 3.3), counted
    split_section(log, mismatches)       the joined words with a space inside (#177), counted
    with_tags_around(section, under)     split_section's result, with the joined words that a tag's own spoken text hides
    scan_section(before, after, …)       the soft hyphens apply.py marked on scanned pages, each one found again in the finished PDF
    page_marks(before, after, …)         opened: page number -> what scan_section needs of that page (for lib/pagework.each)

A scanned page's line-end hyphen keeps its character and its font: only a mark is put around it in the page's content,
/Span <</ActualText U+00AD>> BDC … EMC. scan_section trusts nothing in apply.py's log but where to look. It reads the marks from
the finished PDF twice, by pikepdf (the bytes of the mark, how its text is drawn) and by pdfplumber (the character, where it stands),
and holds them against the marks that the input had.

How a place in the log (log['scan_hyphens']['written']) is read:
- `stream`: 'page' for the page's own content, else "N G", the number that the form had in the PDF apply.py read. Saving gives the
  objects new numbers, so the number is looked up on that page of the input, and the form drawn under the same names is taken.
- `op_index`: which soft-hyphen mark of that marked content it is, counted from 0 in the order they are drawn, with those the input had.
- `char`: which character of that marked content the hyphen is, counted from 0 in the order they are drawn, with every space and every
  letter. `at`: where it stands on the page [x0, top]. A page can break the same word twice, so only these two tell which hyphen is meant.
- `a`, `b`, `hyphen`: the letters before the hyphen, the start of the next word, and the character itself.
A record without `char` or `at` proves nothing: its mark is a problem.
"""

import collections
import contextlib
import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page
from lib import contentops, hyphens, mcsplit, noroomwords, pagework, tagfix

import pdfplumber
import pikepdf

SOFT = '\u00ad'
SOFT_BYTES = b'\xfe\xff\x00\xad'  # U+00AD as a PDF text string: UTF-16BE with its byte order mark
HIDDEN = 3  # the text rendering mode that draws nothing
FORMS_DEEP = 8  # forms inside forms that are followed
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


class _Reader:
    """A page's spoken texts in the order they are drawn, and the forms it draws."""

    def __init__(self, page: pikepdf.Page) -> None:
        self.marks: list[Mark] = []
        self.forms: dict[Path, tuple[int, int]] = {}  # names from the page down -> the form's number in this file
        self.draws: collections.Counter[tuple[int, int]] = collections.Counter()
        self.soft: collections.Counter[tuple[Path, int | None]] = collections.Counter()
        self.open: list[tuple[tuple[Path, int] | None, bool, Mark | None]] = []  # (run, decoration, spoken text)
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
                place = (path, mark.run[1] if mark.run else None)
                mark.index = self.soft[place]
                self.soft[place] += 1
            self.marks.append(mark)
        self.open.append((run, tag == '/Artifact', mark))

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
        for operands, operator in pikepdf.parse_content_stream(stream, contentops.FILTER):
            op = str(operator)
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
            elif op == 'Tr':
                mode = int(operands[0])
            elif op in contentops.SHOW:
                self.show(operands, op, font, mode)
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

    def paths(self, number: str) -> list[Path]:
        """Where the page draws the form with this number ("N G")."""
        return [path for path, (n, g) in self.forms.items() if f'{n} {g}' == number]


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
Place = tuple[float, float] | None


def _own_chars(chars: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    out = collections.defaultdict(list)
    for c in chars:
        if c.get('spoken'):
            out[c['spoken'][0]].append(c)
    return out


def _places(marks: list[Mark], own: dict[int, list[dict[str, Any]]]) -> list[Place]:
    """Where each mark's character stands; None for a mark without one, or inside other spoken text."""
    return [(own[m.number][0]['x0'], own[m.number][0]['top']) if own.get(m.number) else None for m in marks]


def _unpaired(before: list[Place], after: list[Place]) -> tuple[int, int]:
    """(marks of the input that are gone, marks that are new): each mark is paired with one at the same place."""
    left = list(before)
    new = 0
    for place in after:
        same = next(
            (
                i
                for i, was in enumerate(left)
                if (place is None and was is None)
                or (place and was and abs(place[0] - was[0]) <= NEAR and abs(place[1] - was[1]) <= NEAR)
            ),
            None,
        )
        if same is None:
            new += 1
        else:
            left.pop(same)
    return len(left), new


def _find(row: dict[str, Any], before: _Reader, after: _Reader) -> tuple[Mark | None, str | None]:
    """The mark that a row of the log names, or why it isn't there."""
    stream = str(row.get('stream'))
    paths = [()] if stream == 'page' else before.paths(stream)
    if len(paths) != 1 or (paths[0] and paths[0] not in after.forms):
        return None, 'the text it belongs to was not found on the page'
    if paths[0] and after.draws[after.forms[paths[0]]] != 1:
        return None, 'its text is drawn more than once'
    for mark in after.marks:
        if mark.soft and mark.path == paths[0] and mark.run and mark.run[1] == row.get('mcid'):
            if mark.index == row.get('op_index'):
                return mark, None
    return None, 'no soft hyphen is marked there'


def _check_page(
    pdfs: tuple[pikepdf.Pdf, pikepdf.Pdf],
    known: tuple[dict, dict],
    texts: tuple[Any, Any],
    pno: int,
    rows: list[dict[str, Any]],
    quick: bool,
) -> dict[str, Any]:
    """{'before', 'after': soft hyphens marked; 'rows': [(why or None, form number or None, MCID)]; 'gone', 'new'; 'forms': draws of
    the forms that hold one}. quick: a page that the log doesn't name is left alone when as many spoken texts are named as before."""
    was, now = (pdf.pages[pno - 1] for pdf in pdfs)
    result = {'before': 0, 'after': 0, 'rows': [], 'gone': 0, 'new': 0, 'forms': {}}
    if not rows:
        counts = spoken_texts(was, known[0]), spoken_texts(now, known[1])
        if counts == (0, 0) or (quick and counts[0] == counts[1]):
            return result
    before, after = _Reader(was), _Reader(now)
    soft_before, soft_after = [m for m in before.marks if m.soft], [m for m in after.marks if m.soft]
    result['before'], result['after'] = len(soft_before), len(soft_after)
    named = {after.forms[m.path] for m in soft_after if m.path}
    result['forms'] = {form: after.draws[form] for form in named}
    if not rows and not soft_before and not soft_after:
        return result
    chars = texts[1].pages[pno - 1].chars
    own = _own_chars(chars)
    taken = set()
    for row in rows:
        mark, why = _find(row, before, after)
        if mark is not None and mark.number in taken:
            mark, why = None, 'the record names this mark twice'
        if mark is not None:
            taken.add(mark.number)
            why = mark_problem(mark, own.get(mark.number, []), chars, row)
        form = after.forms[mark.run[0]] if mark is not None and mark.run and mark.run[0] else None
        result['rows'].append((why, form, row.get('mcid')))
    others = [m for m in soft_after if m.number not in taken]
    if soft_before or others:
        old = _places(soft_before, _own_chars(texts[0].pages[pno - 1].chars)) if soft_before else []
        result['gone'], result['new'] = _unpaired(old, _places(others, own))
    for text in texts:
        text.pages[pno - 1].close()
    return result


@contextlib.contextmanager
def page_marks(
    before: str, after: str, rows: dict[int, list[dict[str, Any]]], quick: bool
) -> Iterator[Callable[[int], dict[str, Any] | None]]:
    """For lib/pagework.each. A page that can't be read gives None."""
    with (
        pikepdf.open(before) as was,
        pikepdf.open(after) as now,
        pdfplumber.open(before) as was_text,
        pdfplumber.open(after) as now_text,
    ):
        known: tuple[dict, dict] = ({}, {})

        def one(pno: int) -> dict[str, Any] | None:
            try:
                return _check_page((was, now), known, (was_text, now_text), pno, rows.get(pno, []), quick)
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
    kept = {k: row.get(k) for k in ('page', 'stream', 'mcid', 'op_index')}
    return {**kept, 'word': f'{row.get("a") or ""}{row.get("hyphen") or ""}{row.get("b") or ""}', 'why': why}


def _rows_by_page(written: list[dict[str, Any]], pages: int) -> tuple[dict[int, list], list[dict[str, Any]]]:
    rows, problems = collections.defaultdict(list), []
    for row in written:
        page = row.get('page')
        if isinstance(page, int) and 1 <= page <= pages:
            rows[page].append(row)
        else:
            problems.append(_problem(row, 'the PDF has no such page'))
    return dict(rows), problems


def scan_section(
    before: str,
    after: str,
    log: dict[str, Any],
    pages: int,
    tag_over: Callable[[int, tuple[int, int] | None, int], Any],
    under_spoken_text: int = 0,
) -> dict[str, Any] | None:
    """The soft hyphens that apply.py marked on scanned pages, found again in the finished PDF. None when its log names none.

    before, after: the PDFs. tag_over(page, form number or None, MCID): the tag that holds this text in the finished PDF, or None.
    under_spoken_text: verify.py's count of tags written inside text that has its own spoken text."""
    written = log.get('written') or []
    if not (written or log.get('marked') or log.get('found')):
        return None
    rows, problems = _rows_by_page(written, pages)
    if log.get('marked') != len(written):
        problems.append(_problem({}, 'the record counts more or fewer marks than it lists'))
    totals, draws, verified = collections.Counter(), collections.Counter(), 0
    holding = []  # (row, form) of the marks that are right by themselves
    numbers = range(1, pages + 1)
    for pno, got in zip(numbers, pagework.each(page_marks, (before, after, rows, not written), numbers)):
        if got is None:
            problems += [_problem(row, 'the page could not be read') for row in rows.get(pno) or [{'page': pno}]]
            continue
        totals.update(before=got['before'], after=got['after'])
        draws.update(got['forms'])
        for row, (why, form, mcid) in zip(rows.get(pno, []), got['rows']):
            why = why or _tree_problem(tag_over(pno, form, mcid))
            if why:
                problems.append(_problem(row, why))
            else:
                holding.append((row, form))
        problems += [_problem({'page': pno}, 'a soft hyphen that the original marks is gone')] * got['gone']
        problems += [_problem({'page': pno}, 'a soft hyphen is marked that is not in the record')] * got['new']
    counted: collections.Counter[str] = collections.Counter()
    for row, form in holding:
        if form is not None and draws[form] != 1:
            problems.append(_problem(row, 'its text is drawn more than once'))
        else:
            verified += 1
            if row.get('counted') and row['counted'] not in NOT_WORDS:
                counted[row['counted']] += 1
    expected = totals['before'] + len(written)
    if totals['after'] != expected and not problems:
        problems.append(_problem({}, 'the PDF has more or fewer marked soft hyphens than it should'))
    problems.sort(key=lambda p: (p['page'] is None, p['page'] or 0))
    return {
        'found': log.get('found') or 0,
        'marked': len(written),
        'verified': verified,
        'counted_as_left': dict(counted),  # those of them that hyphen_section counts too, by its reason
        'all_match': not problems and not under_spoken_text,
        'mismatches': len(problems),
        'problems': problems,  # all of them: with the record's list of marks, each mark's own result
        'soft_hyphens': {'original': totals['before'], 'result': totals['after'], 'expected': expected},
        'under_spoken_text': under_spoken_text,
        'left_by_reason': dict(log.get('left') or {}),
    }
