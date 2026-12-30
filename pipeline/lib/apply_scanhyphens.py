"""apply_scanhyphens.py: words broken by a hyphen at a line's end in the hidden text of scanned pages (sponsor checklist 3.1 to 3.3).

    mark_scan_hyphens(run)     the last step before the save: finds the words, replaces their hyphens, reads the pages again

The hyphen that breaks "anthol-" | "ogy" is drawn, alone, in a hidden font that says soft hyphen (U+00AD) and is exactly as wide and as high
as the hyphen it replaces (lib/lineendfont.py):

    (anthol) Tj  /HL0 10 Tf  [0 <0101>] TJ  /F1 10 Tf

so the text itself says that the hyphen is there only because the line ends. The picture of the page, every other character, the tags and the MCIDs stay
as they were, and so do the letter spacing, the word spacing and the width of the text. This is no correction of the OCR text: it is never
listed in ocr_text_rewritten, and the approval of the OCR text holds (lib/ocrtext.py reads the hyphen the page prints). Words in visible text are
op_hyphens' (lib/apply_spoken.py), which leaves these alone.

- Only text that is drawn invisibly (text mode 3) over a picture of the page counts as scanned text. The words are found with the rules
  of lib/hyphens.py, on the text as every other step left it: the PDF is written to a temporary file and its pages are read from there, so
  no position is carried over from an earlier step.
- Only the hyphen-minus is replaced. A word broken with another hyphen character stays as it is.
- The two halves have to be read one after the other in the tag tree. What is not proven is left as it is, with its reason.
- Splitting an operator moves nothing: see split_show(). Each page changed is read again, and one whose characters or word boundaries
  are not exactly as before gets its old content and its old fonts back.

run.log['scan_hyphens'] = {found, marked, left: {reason: count}, written: [{page, stream, mcid, op_index, char, at, a, b, hyphen, counted,
                                                                         way, font, code, width, was_font}]}
    found      the broken words the rules would join, in scanned text; found = marked + what is left
    stream     'page', or the form's object number in the PDF that apply.py has open ('12 0')
    op_index   which of the soft-hyphen marks of that (page, stream, mcid) it is, from 0, in drawing order: the characters of the hidden font
               and the spoken texts that say soft hyphen. Those that were there before count too
    char       which character of that marked content the hyphen is, from 0, in drawing order; at: where it stands, [x0, top]. They tell
               two breaks of the same word on one page apart (lib/verifyhyphens.py)
    a, b, hyphen  the letters of the two halves as they are drawn, without the hyphen; the hyphen that was replaced
    counted    why op_hyphens left the word as printed (a reason of log['hyphens']['left']), None when it didn't see it
    way        'soft_hyphen_font'. Older records have none: their hyphens got a mark with a spoken text, /Span <</ActualText U+00AD>>
    font, code, width  the hidden font's name, the character's code in it, and its width (1/1000 em); was_font: the replaced hyphen's font
"""

import collections
import contextlib
import functools
import os
import re
import tempfile
from collections.abc import Callable, Collection, Iterator
from typing import Any, NamedTuple

import pikepdf
import pypdfium2 as pdfium

from lib import affixes, hidfont, hyphens, langtag, lineendfont, ocrtext, ocrwords, pagework, plpages, tagfix
from lib import pdfium_fix  # noqa: F401  a helper process has nobody else to import it: PDFium's pages close in their own thread
from lib.apply_run import ApplyRun, ok
from lib.apply_tree import (
    CT_INLINE,
    CT_SPOKEN,
    TEXT_OPS,
    S,
    _parsed,
    is_elem,
    kids,
    kids_kept,
    mapped,
    mc_entry_index,
    reindex,
    run_of,
    skey,
)

SOFT_HYPHEN = '\u00ad'
WAY = 'soft_hyphen_font'
REPLACED = '-'  # the only hyphen character that is replaced
SPACE = 32  # a code that gets the word spacing on top of its width
HIDDEN = 3  # the text mode that draws nothing. Mode 7 clips what is drawn after it, so it is never touched
NONBREAKING = '\u2011'
HIDDEN_RX = re.compile(rb'(?<![\d.])3(?:\.0*)?\s+Tr\b')  # a content stream that may draw hidden text
DEEPEST = 8  # forms inside forms
MOVED = 0.001  # points: a character's edge may not differ by more
SAME_PLACE = 1.5  # points: a hyphen that op_hyphens saw is the same one when it stands this near, also after the OCR text was corrected
# PDFium reads a hyphen that breaks a word as U+FFFE and goes on with the next line; one it doesn't see as such stays a hyphen, with a
# line break. Drawn by an operator of its own it is sometimes seen where it wasn't: the text is the same
BROKEN_LINE = re.compile('[-\u2010\u00ad]\r?\n')

# Running text: a double-spaced line is looked for only here, never in a note, a caption, a table, a heading or an index
RUNNING = {'P', 'LBody', 'LI', 'BlockQuote'}
NOT_RUNNING = {'Table', 'Note', 'FENote', 'Caption', 'Figure', 'Formula', 'Form', 'TOC', 'TOCI', 'Index'}
# Tags whose text can go on in the next tag of the same kind: some scans have a tag for each printed line
GOES_ON = {'P', 'LBody'}
NOT_TEXT = {'Figure', 'Formula', 'Form'}

Char = dict[str, Any]
# (stream, MCID): stream None for the page's own content, else the form's object number
Run = tuple[int | str | None, int | None]


class Show(NamedTuple):
    """One text-showing operator of a page."""

    path: tuple[str, ...]  # the names of the forms from the page down to the stream it stands in; () for the page
    index: int  # its instruction in that stream
    width: int  # bytes per character code, 0 when that isn't certain
    codes: int
    mode: int
    down: bool  # its font runs down the page
    font: Any
    own_stream: bool  # its MCID was given in the stream it stands in
    artifact: bool
    spoken: str | None  # the spoken text around it, '' when that is an /Alt or an /E
    lang: str | None  # the /Lang of the marks around it
    set_by: (
        tuple[Any, Any] | None
    )  # the operands of the Tf that set its font in the stream it stands in; None: set outside it


class Stream(NamedTuple):
    owner: Any  # the page or the form
    instructions: list[Any]
    resources: Any  # those its names are looked up in, its own or the ones it takes over


class PageContent:
    """A page's text operators as they stand in the open PDF, forms included, in drawing order."""

    def __init__(self) -> None:
        self.streams: dict[tuple[str, ...], Stream] = {}
        self.shows: dict[Run, list[Show]] = collections.defaultdict(list)
        # the soft-hyphen marks: the stream each stands in and its place there, of the BDC or of the operator that draws it in the hidden font
        self.marks: dict[Run, list[tuple[tuple[str, ...], int]]] = collections.defaultdict(list)


class Mark(NamedTuple):
    """An open marked-content sequence."""

    artifact: bool
    mcid: int | None
    stream: int | str | None
    path: tuple[str, ...]
    spoken: str | None
    lang: str | None


class Site(NamedTuple):
    """A hyphen to replace: the operator that draws it and its place among that operator's codes."""

    run: Run
    show: Show
    code: int
    pair: dict[str, Any]
    char: int  # its place among all the characters of its marked content
    width: float  # how wide its font draws it, in 1/1000 em


class Left(Exception):
    """Why a word stays as it is."""


# ================================================================== the pages as they are now
def _code_width(font: Any) -> int:
    if str(font.get('/Subtype')) != '/Type0':
        return 1
    return 2 if str(font.get('/Encoding')) in ('/Identity-H', '/Identity-V') else 0


def _strings(instruction: Any) -> list[bytes]:
    shown = instruction.operands[-1]
    if str(instruction.operator) == 'TJ':
        return [bytes(x) for x in shown if isinstance(x, pikepdf.String)]
    return [bytes(shown)]


def _mark(operands: Any, resources: Any, stream: int | str | None, path: tuple[str, ...]) -> Mark:
    props = tagfix.bdc_props(operands, resources)
    props = {} if props is None else props
    spoken = None
    if any(key in props for key in CT_SPOKEN):
        spoken = str(props['/ActualText']) if '/ActualText' in props else ''
    return Mark(
        artifact=str(operands[0]) == '/Artifact',
        mcid=int(props['/MCID']) if '/MCID' in props else None,
        stream=stream,
        path=path,
        spoken=spoken,
        lang=str(props['/Lang']) if '/Lang' in props else None,
    )


def _run_of_marks(marks: list[Mark]) -> tuple[Run, Mark | None]:
    """The run that text under these marks belongs to, as lib/plumb_fix.py gives it to each character, and the mark that names it."""
    if any(m.artifact for m in marks):
        return (None, None), None
    near = next((m for m in reversed(marks) if m.mcid is not None), None)
    return ((near.stream, near.mcid), near) if near else ((None, None), None)


def read_content(run: ApplyRun, pno: int) -> PageContent:
    """The page's content and the forms it draws. Every code shown is one character of pdfplumber's, in the same order."""
    found = PageContent()
    page = run.pages[pno - 1]
    _read_stream(run, found, page, None, (), tagfix.inherited(page, '/Resources') or {}, (None, 0), [])
    return found


def _read_stream(
    run: ApplyRun,
    found: PageContent,
    owner: Any,
    stream: int | str | None,
    path: tuple[str, ...],
    resources: Any,
    state: tuple[Any, int],
    around: list[Mark],
) -> None:
    font, mode = state
    set_by = None
    fonts, objects = resources.get('/Font') or {}, resources.get('/XObject') or {}
    marks, saved = list(around), []
    instructions = _parsed(run, owner)
    found.streams[path] = Stream(owner, instructions, resources)
    for i, instruction in enumerate(instructions):
        op, operands = str(instruction.operator), instruction.operands
        if op == 'BDC':
            marks.append(_mark(operands, resources, stream, path))
            if marks[-1].spoken == SOFT_HYPHEN:
                found.marks[_run_of_marks(marks)[0]].append((path, i))
        elif op == 'BMC':
            marks.append(Mark(str(operands[0]) == '/Artifact', None, stream, path, None, None))
        elif op == 'EMC':
            if len(marks) > len(around):
                marks.pop()
        elif op == 'q':
            saved.append((font, mode, set_by))
        elif op == 'Q':
            if saved:
                font, mode, set_by = saved.pop()
        elif op == 'Tf':
            font, set_by = fonts.get(operands[0]), (operands[0], operands[1])
        elif op == 'gs':
            if '/Font' in ((resources.get('/ExtGState') or {}).get(operands[0]) or {}):
                font = set_by = None  # a font set this way isn't followed
        elif op == 'Tr':
            mode = int(operands[0])
        elif op == 'Do':
            x = objects.get(operands[0])
            if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form' and len(path) < DEEPEST:
                inside = x.get('/Resources') or resources
                _read_stream(run, found, x, skey(x), (*path, str(operands[0])), inside, (font, mode), marks)
        elif op in TEXT_OPS and font is not None:
            key, named_by = _run_of_marks(marks)
            width = _code_width(font)
            lengths = [len(s) for s in _strings(instruction)]
            if any(n % (width or 2) for n in lengths):
                width = 0
            found.shows[key].append(
                Show(
                    path=path,
                    index=i,
                    width=width,
                    codes=sum(lengths) // (width or 2),
                    mode=mode,
                    down=str(font.get('/Encoding')).endswith('-V'),
                    font=font,
                    own_stream=named_by is not None and named_by.path == path,
                    artifact=any(m.artifact for m in marks),
                    spoken=next((m.spoken for m in marks if m.spoken is not None), None),
                    lang=next((m.lang for m in reversed(marks) if m.lang is not None), None),
                    set_by=set_by,
                )
            )
            if lineendfont.in_family(font.get('/BaseFont')):
                found.marks[key] += [(path, i)] * found.shows[key][-1].codes


@contextlib.contextmanager
def reading(path: str) -> Iterator[Callable[[int], tuple[plpages.Page, str]]]:
    """For lib/pagework.py: a page number's characters and pictures as pdfplumber reads them, and its text as PDFium does."""
    document = pdfium.PdfDocument(path)
    try:
        with plpages.reading(path) as page_of:

            def one(n: int) -> tuple[plpages.Page, str]:
                page = document[n - 1]
                text_page = page.get_textpage()
                try:
                    return page_of(n), text_page.get_text_range()
                finally:
                    text_page.close()
                    page.close()

            yield one
    finally:
        document.close()


class Snapshot:
    """The open PDF as a file, for the pages that are read from it."""

    def __init__(self, run: ApplyRun, folder: str, name: str) -> None:
        self.path = os.path.join(folder, name)
        run.pdf.save(self.path, compress_streams=False, object_stream_mode=pikepdf.ObjectStreamMode.preserve)

    def pages(self, run: ApplyRun, wanted: list[int]) -> dict[int, tuple[plpages.Page, str]]:
        """{page: (its Page, PDFium's text)}. A save gives every object a new number, so each character's stream is given back the
        number that the form has in the open PDF: the two are found by the same names."""
        got = dict(zip(wanted, pagework.each(reading, (self.path,), wanted)))
        with pikepdf.open(self.path) as saved:
            for pno, (page, _text) in got.items():
                own = {None: None}
                own |= _form_numbers(saved.pages[pno - 1], run.pages[pno - 1])
                for c in page.chars:
                    c['mcs'] = own.get(c.get('mcs'), 'unknown')
        return got


def _form_numbers(saved: Any, live: Any) -> dict[int | str, int | str]:
    """{a form's number in the saved file: its number in the open PDF} for the forms that a page reaches."""
    out: dict[int | str, int | str] = {}

    def match(a: Any, b: Any, depth: int) -> None:
        theirs, ours = tagfix.xforms(a), tagfix.xforms(b)
        for name in theirs.keys() & ours.keys():
            x, y = theirs[name], ours[name]
            if skey(x) in out:
                continue
            out[skey(x)] = skey(y)
            if depth < DEEPEST:
                match(x.get('/Resources') or a, y.get('/Resources') or b, depth + 1)

    match(tagfix.inherited(saved, '/Resources') or {}, tagfix.inherited(live, '/Resources') or {}, 1)
    return out


# ================================================================== which pages are worth reading
def _over_picture(c: Char, images: list[dict[str, Any]]) -> bool:
    x, y = (c['x0'] + c['x1']) / 2, (c['top'] + c['bottom']) / 2
    return any(i['x0'] <= x <= i['x1'] and i['top'] <= y <= i['bottom'] for i in images)


def _may_hide_text(owner: Any, resources: Any, depth: int = 0) -> bool:
    """The page or form, or a form it draws, sets the invisible text mode somewhere."""
    content = owner if isinstance(owner, pikepdf.Stream) else owner.obj.get('/Contents')
    parts = list(content) if isinstance(content, pikepdf.Array) else [content]
    if any(isinstance(x, pikepdf.Stream) and HIDDEN_RX.search(x.read_bytes()) for x in parts):
        return True
    return depth < DEEPEST and any(
        _may_hide_text(x, x.get('/Resources') or resources, depth + 1) for x in tagfix.xforms(resources).values()
    )


def scanned_pages(run: ApplyRun) -> list[int]:
    """The pages that hold a hyphen over a picture and may draw hidden text. Most books have none, and nothing more is done for them."""
    out = []
    for pno, page in enumerate(run.PL.pages, 1):
        if not page.images or not any(
            c['text'].rstrip()[-1:] in hyphens.HY and _over_picture(c, page.images)
            for c in page.chars
            if c['text'].strip()
        ):
            continue
        live = run.pages[pno - 1]
        if _may_hide_text(live, tagfix.inherited(live, '/Resources') or {}):
            out.append(pno)
    return out


# ================================================================== the forms, each with the places that draw it
class FormDraws:
    """Which streams draw each form of the document, however deep: pages, forms, appearances of annotations, patterns. A change in a
    form shows wherever it is drawn, so only a form with one single way from one page to it may be changed."""

    def __init__(self, run: ApplyRun) -> None:
        self.by: dict[Any, list[Any]] = collections.defaultdict(list)
        self.seen: set[Any] = set()
        for number, page in enumerate(run.pages):
            resources = tagfix.inherited(page, '/Resources') or {}
            self._read(('page', number), page, resources)
            self._patterns(resources)
            for annotation in page.obj.get('/Annots') or []:
                self._appearances(annotation.get('/AP'))

    def once(self, form: Any) -> bool:
        """The form is drawn once, by a page, or by a form that is itself drawn once."""
        key, passed = form.objgen, set()
        while key not in passed:
            passed.add(key)
            drawn = self.by.get(key, [])
            if key == (0, 0) or len(drawn) != 1:
                return False
            if drawn[0][0] == 'page':
                return True
            if drawn[0][0] != 'form':
                return False
            key = drawn[0][1]
        return False

    def _read(self, name: tuple[str, Any], owner: Any, resources: Any) -> None:
        for instruction in pikepdf.parse_content_stream(owner, 'Do'):
            x = tagfix.xforms(resources).get(str(instruction.operands[0])) if len(instruction.operands) else None
            if x is not None:
                self.by[x.objgen].append(name)
                self._inside(x, resources)

    def _inside(self, form: Any, resources: Any) -> None:
        if form.objgen not in self.seen:
            self.seen.add(form.objgen)
            own = form.get('/Resources') or resources
            self._read(('form', form.objgen), form, own)
            self._patterns(own)

    def _patterns(self, resources: Any) -> None:
        for pattern in (resources.get('/Pattern') or {}).values():
            if isinstance(pattern, pikepdf.Stream) and pattern.objgen not in self.seen:
                self.seen.add(pattern.objgen)
                self._read(('other', pattern.objgen), pattern, pattern.get('/Resources') or {})

    def _appearances(self, x: Any) -> None:
        if isinstance(x, pikepdf.Stream):
            self.by[x.objgen].append(('other', None))
            self._inside(x, {})
        elif isinstance(x, pikepdf.Dictionary):
            for value in x.values():
                self._appearances(value)


# ================================================================== the tag tree, as the other steps left it
class Tags:
    """The tags over the runs of the pages looked at. Nothing is written to the tag tree while it is in use."""

    def __init__(self, run: ApplyRun) -> None:
        self.run = run
        self.places: dict[Any, dict[Any, int]] = {}  # a tag -> {a tag in it: its place there}
        language = run.pdf.Root.get('/Lang')
        self.document_lang = _language(None if language is None else str(language))

    def owner(self, pno: int, key: Run) -> tuple[Any, Any] | None:
        """(the tag that holds the run, the form's objgen or None), or None when no tag or more than one does."""
        stream, mcid = key
        if stream is None:
            tag = self.run.owner.get((pno, mcid))
            return None if tag is None else (tag, None)
        named = [(tag, form) for tag, form in self.run.fowner.get((pno, mcid), []) if skey(form) == stream]
        return (named[0][0], named[0][1].objgen) if len(named) == 1 else None

    def upward(self, tag: Any) -> Iterator[Any]:
        for _ in range(300):
            if tag is None or not is_elem(self.run, tag):
                return
            yield tag
            tag = self.run.parent_of.get(tag.objgen)

    def kind(self, tag: Any) -> str:
        return mapped(self.run, S(tag))

    def block(self, tag: Any) -> Any:
        """The nearest tag that isn't part of a line of text."""
        return next((t for t in self.upward(tag) if self.kind(t) not in CT_INLINE), None)

    def running_text(self, pno: int, key: Run) -> Any:
        """The number of the paragraph a run stands in, or None when it isn't running text."""
        at = self.owner(pno, key)
        if at is None:
            return None
        above = {self.kind(t) for t in self.upward(at[0])}
        block = self.block(at[0])
        if block is None or self.kind(block) not in RUNNING or above & NOT_RUNNING:
            return None
        return block.objgen

    def language(self, tag: Any) -> str | None:
        said = next((str(t['/Lang']) for t in self.upward(tag) if '/Lang' in t), None)
        return self.document_lang if said is None else _language(said)

    def after(self, pno: int, key: Run) -> Iterator[tuple[int, Any, int] | None]:
        """What is read after a run: (page, stream, MCID) of each run in turn, None for a picture, an annotation or a tag with a spoken text."""
        tag, form = self.owner(pno, key) or (None, None)
        at = None if tag is None else mc_entry_index(self.run, tag, pno, key[1], form)
        while tag is not None and at is not None:
            for entry in kids(self.run, tag)[at + 1 :]:
                yield from self._inside(entry, self.run.eff_pg.get(tag.objgen))
            above = self.run.parent_of.get(tag.objgen)
            at = None if above is None else self._place(above, tag)
            tag = above

    def _inside(self, entry: Any, page: int | None) -> Iterator[tuple[int, Any, int] | None]:
        if is_elem(self.run, entry):
            if any(k in entry for k in CT_SPOKEN) or self.kind(entry) in NOT_TEXT:
                yield None
                return
            for inner in kids(self.run, entry):
                yield from self._inside(inner, self.run.eff_pg.get(entry.objgen))
        else:
            yield run_of(self.run, entry, page)

    def _place(self, above: Any, tag: Any) -> int | None:
        if above.objgen not in self.places:
            self.places[above.objgen] = {
                k.objgen: i for i, k in enumerate(kids(self.run, above)) if isinstance(k, pikepdf.Dictionary)
            }
        return self.places[above.objgen].get(tag.objgen)


def _language(value: str | None) -> str | None:
    return None if value is None else langtag.norm(value)


# ================================================================== one word: may its hyphen be replaced?
class ScannedPage:
    """One page as it stands now: its characters, the operators that draw them and the tags over them."""

    def __init__(self, run: ApplyRun, pno: int, page: plpages.Page, tags: Tags, forms: Callable[[], FormDraws]) -> None:
        self.pno, self.page, self.tags, self.forms = pno, page, tags, forms
        self.content = read_content(run, pno)
        self.chars: dict[Run, list[Char]] = collections.defaultdict(list)
        for c in page.chars:
            self.chars[_run_key(c)].append(c)
        self.places: dict[Run, dict[int, tuple[Show, int]] | None] = {}

    def block_of(self, c: Char) -> Any:
        return self.tags.running_text(self.pno, _run_key(c))

    def drawn_by(self, c: Char) -> tuple[Show, int] | None:
        """(the operator that draws a character, its place among that operator's codes), or None when the two don't line up."""
        key = _run_key(c)
        if key not in self.places:
            codes = [(show, i) for show in self.content.shows.get(key, ()) for i in range(show.codes)]
            fits = all(show.width for show in self.content.shows.get(key, ())) and len(codes) == len(self.chars[key])
            self.places[key] = {id(x): at for x, at in zip(self.chars[key], codes)} if fits else None
        places = self.places[key]
        return None if places is None else places[id(c)]

    def is_hidden(self, c: Char) -> bool:
        """The hyphen is hidden text, or stands in a run with hidden text whose operators can't be told apart."""
        at = self.drawn_by(c)
        if at is not None:
            return at[0].mode == HIDDEN
        return any(show.mode == HIDDEN for show in self.content.shows.get(_run_key(c), ()))

    def site(self, pair: dict[str, Any]) -> Site:
        """Where the pair's hyphen is drawn. Raises Left with the reason when it is not one to replace."""
        hyphen, letters = pair['hy'], pair['first'] + pair['second']
        key = _run_key(hyphen)
        if any(c.get('tag') == 'Artifact' for c in letters):
            raise Left('artifact')
        if any(c.get('mcid') is None for c in letters):
            raise Left('untagged')
        shows = [self.drawn_by(c) for c in letters]
        if None in shows:
            raise Left('not_placeable')
        show, code = self.drawn_by(hyphen)
        self._scanned_text(pair, letters, [s for s, _code in shows])
        if hyphen['text'] == NONBREAKING:
            raise Left('nonbreaking')
        if ocrwords.URL.search(pair['words']):
            raise Left('url')
        if show.spoken == SOFT_HYPHEN:
            raise Left('marked_before')
        if any(s.spoken is not None for s, _code in shows):
            raise Left('spoken')
        if hyphen['text'] != REPLACED or not show.own_stream or not self._draws(show, code, hyphen['text']):
            raise Left('not_placeable')
        width = self._width(show, code)
        if show.path and not self.forms().once(self.content.streams[show.path].owner):
            raise Left('shared_form')
        self._read_together(letters)
        self._one_language(letters, [s for s, _code in shows])
        return Site(key, show, code, pair, next(i for i, c in enumerate(self.chars[key]) if c is hyphen), width)

    def _scanned_text(self, pair: dict[str, Any], letters: list[Char], shows: list[Show]) -> None:
        for key in {_run_key(c) for c in letters}:
            drawn = [(c, self.drawn_by(c)[0]) for c in self.chars[key] if c['text'].strip()]
            if any(show.mode != HIDDEN for _c, show in drawn):
                raise Left('visible')
        if any(show.down for show in shows) or any(c.get('upright') is False for c in letters):
            raise Left('rotated')
        for half in (pair['first'], pair['second']):
            if any(b['x0'] < a['x0'] for a, b in zip(half, half[1:])):
                raise Left('rotated')  # upside down: the letters run to the left
        if not all(_over_picture(c, self.page.images) for c in letters):
            raise Left('no_picture')

    def _draws(self, show: Show, code: int, hyphen: str) -> bool:
        """The code at that place really is the hyphen, and its operator is one that can be split."""
        instruction = self.content.streams[show.path].instructions[show.index]
        if str(instruction.operator) not in ('Tj', 'TJ'):
            return False
        return ocrtext.decoder(show.font)(self._code(show, code)) == hyphen

    def _code(self, show: Show, code: int) -> bytes:
        instruction = self.content.streams[show.path].instructions[show.index]
        return b''.join(_strings(instruction))[code * show.width : (code + 1) * show.width]

    def _width(self, show: Show, code: int) -> float:
        """How wide the hyphen's font draws it. Raises Left when that, or the font to go back to afterwards, isn't certain."""
        known, value = hidfont.widths(show.font), int.from_bytes(self._code(show, code), 'big')
        if known is None or known[0] != show.width or known[2] or value == SPACE or show.set_by is None:
            raise Left('not_placeable')
        width = float(known[1](value))
        try:
            lineendfont.heights_of(show.font)
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            raise Left('not_placeable') from None
        if not 0 < width <= lineendfont.HIGHEST:
            raise Left('not_placeable')
        return width

    def _read_together(self, letters: list[Char]) -> None:
        """The runs of the word follow each other in the tag tree, with nothing read between them, in one tag or in two that go on."""
        keys = list(dict.fromkeys(_run_key(c) for c in letters))
        owners = [self.tags.owner(self.pno, key) for key in keys]
        if None in owners:
            raise Left('untagged')
        for tag, _form in owners:
            for above in self.tags.upward(tag):
                if any(k in above for k in CT_SPOKEN):
                    raise Left('spoken')
                if self.tags.kind(above) == 'Link':
                    raise Left('link')
        blocks = [self.tags.block(tag) for tag, _form in owners]
        if None in blocks:
            raise Left('different_tags')
        if len({b.objgen for b in blocks}) > 1:
            kinds = {self.tags.kind(b) for b in blocks}
            above = {self.tags.kind(t) for b in blocks for t in self.tags.upward(b)}
            if len(kinds) > 1 or not kinds <= GOES_ON or above & NOT_RUNNING:
                raise Left('different_tags')
        inside = {id(c) for c in letters}
        for i, key in enumerate(keys):
            visible = [id(c) in inside for c in self.chars[key] if c['text'].strip()]
            first, last = visible.index(True), len(visible) - 1 - visible[::-1].index(True)
            alone = all(visible[first : last + 1])
            starts, ends = i == 0 or first == 0, i == len(keys) - 1 or last == len(visible) - 1
            if not (alone and starts and ends):
                raise Left('not_next')
            if i and self._next_run(keys[i - 1]) != key:
                raise Left('not_next')

    def _next_run(self, key: Run) -> Run | None:
        """The run read after this one, blank ones passed over; None when something else comes first, or another page."""
        for found in self.tags.after(self.pno, key):
            if found is None or found[0] != self.pno:
                return None
            following = (found[1], found[2])
            if any(c['text'].strip() for c in self.chars.get(following, ())):
                return following
        return None

    def _one_language(self, letters: list[Char], shows: list[Show]) -> None:
        """The spoken text needs a language, from its marks, its tags or the document, or it would fail veraPDF's rules 7.2-30 and 7.2-34."""
        said = set()
        for c, show in zip(letters, shows):
            tag, _form = self.tags.owner(self.pno, _run_key(c))
            said.add(self.tags.language(tag) if show.lang is None else _language(show.lang))
        if None in said:
            raise Left('no_lang')
        if len(said) > 1:
            raise Left('language')


def _run_key(c: Char) -> Run:
    return (None, None) if c.get('mcid') is None else (c.get('mcs'), c['mcid'])


# ================================================================== the replacement
def _instruction(operands: list[Any], operator: str) -> Any:
    return pikepdf.ContentStreamInstruction(operands, pikepdf.Operator(operator))


def split_show(instruction: Any, code: int, width: int, new: bytes, begin: Any, end: Any) -> tuple[list[Any], int]:
    """(the instructions that draw what this Tj or TJ draws, with the code `new` in the place of its code number `code`, alone between the
    instructions begin and end, the place of the one that draws it among them).

    Consecutive operators keep the pen, so nothing moves in a PDF viewer. pdfminer adds the letter spacing (Tc) between two codes of one
    operator only, never between two operators: an operator that goes on after a code therefore begins with the adjustment 0, which
    makes pdfminer add it and moves nothing anywhere. Every adjustment of the original stays, in its order."""
    array = str(instruction.operator) == 'TJ'
    entries = list(instruction.operands[0]) if array else [instruction.operands[0]]
    at, start = 0, code * width
    for at, entry in enumerate(entries):
        if isinstance(entry, pikepdf.String):
            if start < len(bytes(entry)):
                break
            start -= len(bytes(entry))
    else:
        raise ValueError('the operator has no such code')
    whole, hidden = bytes(entries[at]), [pikepdf.String(new)]
    before = [*entries[:at], *([pikepdf.String(whole[:start])] if start else [])]
    after = [*([pikepdf.String(whole[start + width :])] if start + width < len(whole) else []), *entries[at + 1 :]]
    drawn_before, drawn_after = (any(_draws_codes(x) for x in part) for part in (before, after))
    out = []
    if drawn_before:
        out.append(_show(before, array))
        before = [0]
    elif not drawn_after:
        hidden, after = [*hidden, *after], []
    out += [begin, _instruction([pikepdf.Array([*before, *hidden])], 'TJ'), end]
    place = len(out) - 2
    if after:
        goes_on = isinstance(after[0], pikepdf.String)
        out.append(_instruction([pikepdf.Array([0, *after] if goes_on else after)], 'TJ'))
    return out, place


def _draws_codes(entry: Any) -> bool:
    return isinstance(entry, pikepdf.String) and len(bytes(entry)) > 0


def _show(entries: list[Any], array: bool) -> Any:
    if not array and len(entries) == 1:
        return _instruction([entries[0]], 'Tj')
    return _instruction([pikepdf.Array(entries)], 'TJ')


class PageEdit:
    """The hyphens of one page, replaced in its streams all together or not at all. Each stream that changes gets resources of its own, so that
    the fonts named there show nowhere else and go again with it."""

    def __init__(
        self, run: ApplyRun, pno: int, content: PageContent, sites: list[Site], fonts: lineendfont.LineEndFonts
    ) -> None:
        self.run, self.pno, self.fonts = run, pno, fonts
        self.kept: list[Callable[[], None]] = []
        # a site's number -> its stream and the place of the operator that draws the hidden character there
        self.at: dict[int, tuple[tuple[str, ...], int]] = {}
        self.hidden: dict[int, lineendfont.HiddenHyphen] = {}
        by_stream: dict[tuple[str, ...], dict[int, tuple[int, Site]]] = collections.defaultdict(dict)
        for number, site in enumerate(sites):
            if site.show.index in by_stream[site.show.path]:
                raise ValueError('two marks in one operator')
            by_stream[site.show.path][site.show.index] = (number, site)
        try:
            for path, wanted in by_stream.items():
                self._change(path, content.streams[path], wanted)
        except Exception:
            self.undo()
            raise

    def _change(self, path: tuple[str, ...], stream: Stream, wanted: dict[int, tuple[int, Site]]) -> None:
        resources = pikepdf.Dictionary({k: v for k, v in stream.resources.items()})
        named = resources.Font = pikepdf.Dictionary({k: v for k, v in stream.resources.Font.items()})
        out: list[Any] = []
        for i, instruction in enumerate(stream.instructions):
            if i not in wanted:
                out.append(instruction)
                continue
            number, site = wanted[i]
            hidden = self.fonts.hidden_hyphen(site.show.font, site.pair['hy']['text'], site.width, self.pno)
            name, size = site.show.set_by
            begin = _instruction([lineendfont.add_to(named, hidden.font), size], 'Tf')
            back = _instruction([name, size], 'Tf')
            code = hidden.code.to_bytes(2, 'big')
            parts, place = split_show(instruction, site.code, site.show.width, code, begin, back)
            self.at[number], self.hidden[number] = (path, len(out) + place), hidden
            out += parts
        self._write(stream.owner, pikepdf.unparse_content_stream(out), resources)

    def _write(self, owner: Any, data: bytes, resources: Any) -> None:
        if isinstance(owner, pikepdf.Stream):
            old = owner.read_raw_bytes(), owner.get('/Filter'), owner.get('/DecodeParms')
            self.kept.append(functools.partial(_write_back, owner, *old))
            holder = owner
            owner.write(data)
        else:
            holder = owner.obj
            self.kept.append(functools.partial(_put, holder, '/Contents', holder.get('/Contents')))
            holder.Contents = self.run.pdf.make_stream(data)
        self.kept.append(functools.partial(_put, holder, '/Resources', holder.get('/Resources')))
        holder.Resources = resources

    def undo(self) -> None:
        """The page's streams as they were, byte for byte, and their resources."""
        while self.kept:
            self.kept.pop()()
        self.fonts.release(self.pno)


def _write_back(stream: Any, content: bytes, filters: Any, parameters: Any) -> None:
    stream.write(content, filter=filters, decode_parms=parameters)


def _put(holder: Any, key: str, value: Any) -> None:
    if value is None:
        del holder[key]
    else:
        holder[key] = value


# ================================================================== the step
def mark_scan_hyphens(run: ApplyRun) -> None:
    """Every word broken at a line's end in scanned text gets its hyphen replaced, or a reason in the log. APPLY_HYPHENS=off turns it off."""
    if not run.HY_STEP:
        return
    log = run.log['scan_hyphens'] = {'found': 0, 'marked': 0, 'left': {}, 'written': []}
    wanted = scanned_pages(run)
    if not wanted:
        return
    reindex(run)
    left: collections.Counter[str] = collections.Counter()
    with kids_kept(run), tempfile.TemporaryDirectory() as folder:
        # a page whose words were corrected is read again too: its words count as the book's own spellings
        corrected = {run.pidx[k] for k, pairs in run._REWRITES.items() if pairs and k in run.pidx}
        before = Snapshot(run, folder, 'before.pdf').pages(run, sorted({*wanted, *corrected}))
        pages, sites = _find(run, wanted, before, left)
        log['found'] = sum(left.values()) + sum(map(len, sites.values()))
        edits: dict[int, tuple[PageEdit, list[Site]]] = {}
        try:
            edits = _write_checked(run, folder, pages, sites, before, left)
            log['written'] = _records(run, edits)
        except Exception:
            for edit, _sites in edits.values():
                edit.undo()
            raise
    log['marked'], log['left'] = len(log['written']), dict(left)
    if log['marked']:
        ok(run, 'hyphens: line-end hyphen of scanned text marked as a soft hyphen', log['marked'])


def _find(
    run: ApplyRun, wanted: list[int], now: dict[int, tuple[plpages.Page, str]], left: collections.Counter[str]
) -> tuple[dict[int, ScannedPage], dict[int, list[Site]]]:
    """The words to change, page by page, and in `left` the reasons of the others."""
    words = {
        pno: hyphens.words(now[pno][0].chars if pno in now else page.chars) for pno, page in enumerate(run.PL.pages, 1)
    }
    whole, inner = hyphens.spellings(''.join(c['text'] for c in w) for ws in words.values() for w in ws)
    cited = sum(map(affixes.cited, words.values()), collections.Counter())
    tags, forms = Tags(run), functools.cache(functools.partial(FormDraws, run))
    pages, sites = {}, collections.defaultdict(list)
    for pno in wanted:
        chars = now[pno][0].chars
        pages[pno] = page = ScannedPage(run, pno, now[pno][0], tags, forms)
        spaced = functools.cache(functools.partial(hyphens.WideLines, chars, page.block_of))
        ask = functools.partial(_double_spaced, spaced)
        used = set()
        for pair in hyphens.page_pairs(chars, words[pno], page.page.images, whole, inner, spaced=ask):
            if pair['why'] != 'ok' or affixes.keeps(pair['a'], pair['b'], cited) or not page.is_hidden(pair['hy']):
                continue
            try:
                site = page.site(pair)
                if (site.show.path, site.show.index) in used:
                    raise Left('not_placeable')
            except Left as why:
                left[str(why)] += 1
                continue
            used.add((site.show.path, site.show.index))
            sites[pno].append(site)
    return pages, sites


def _double_spaced(spaced: Callable[[], hyphens.WideLines], hyphen: Char, second: Char) -> bool:
    return spaced().holds(hyphen, second)


def _write_checked(
    run: ApplyRun,
    folder: str,
    pages: dict[int, ScannedPage],
    sites: dict[int, list[Site]],
    before: dict[int, tuple[plpages.Page, str]],
    left: collections.Counter[str],
) -> dict[int, tuple[PageEdit, list[Site]]]:
    """Replaces the hyphens and reads the pages again. A page that reads differently is tried once more with only the hyphens that have an
    operator of their own, which need no split; when that differs too, it stays as it was."""
    done: dict[int, tuple[PageEdit, list[Site]]] = {}
    todo = {pno: list(found) for pno, found in sites.items() if found}
    fonts = lineendfont.LineEndFonts(run.pdf)
    try:
        for attempt in ('all', 'alone'):
            for pno, found in todo.items():
                done[pno] = (PageEdit(run, pno, pages[pno].content, found, fonts), found)
            if not todo:
                break
            fonts.finish()
            after = Snapshot(run, folder, f'{attempt}.pdf').pages(run, sorted(todo))
            again = {}
            for pno, found in todo.items():
                if _reads_the_same(before[pno], after[pno], {id(site.pair['hy']) for site in found}):
                    continue
                done.pop(pno)[0].undo()
                alone = [s for s in found if s.show.codes == 1] if attempt == 'all' else []
                left['moved'] += len(found) - len(alone)
                if alone:
                    again[pno] = alone
            todo = again
        fonts.finish()  # without the characters of a page that got its old content back
    except Exception:
        for edit, _found in done.values():
            edit.undo()
        raise
    return done


def _reads_the_same(
    before: tuple[plpages.Page, str], after: tuple[plpages.Page, str], replaced: Collection[int] = ()
) -> bool:
    """The same characters at the same places in the same runs, and the same words for PDFium. replaced: the hyphens (id() of the characters
    before) that are a soft hyphen of the hidden font now, at exactly the same place."""
    (page_a, text_a), (page_b, text_b) = before, after
    if BROKEN_LINE.sub('\ufffe', text_a) != BROKEN_LINE.sub('\ufffe', text_b) or len(page_a.chars) != len(page_b.chars):
        return False
    edges = ('x0', 'x1', 'top', 'bottom', 'size')
    for a, b in zip(page_a.chars, page_b.chars):
        if any(a[k] != b[k] for k in ('mcid', 'mcs', 'upright')) or any(abs(a[k] - b[k]) > MOVED for k in edges):
            return False
        if id(a) in replaced:
            if b['text'] != SOFT_HYPHEN or not lineendfont.in_family(b['fontname']):
                return False
        elif a['text'] != b['text'] or a['fontname'] != b['fontname']:
            return False
    return True


def _records(run: ApplyRun, edits: dict[int, tuple[PageEdit, list[Site]]]) -> list[dict[str, Any]]:
    """The log's record of each replaced hyphen, numbered on the page as it stands now."""
    out = []
    for pno, (edit, sites) in sorted(edits.items()):
        content = read_content(run, pno)
        for number, site in enumerate(sites):
            first, second = site.pair['first'], site.pair['second']
            path, hidden = site.show.path, edit.hidden[number]
            out.append(
                {
                    'page': pno,
                    'stream': '{} {}'.format(*content.streams[path].owner.objgen) if path else 'page',
                    'mcid': site.run[1],
                    'op_index': content.marks[site.run].index(edit.at[number]),
                    'char': site.char,
                    'at': [round(float(site.pair['hy'][edge]), 2) for edge in ('x0', 'top')],
                    'a': ''.join(c['text'] for c in first if c is not site.pair['hy']),
                    'b': ''.join(c['text'] for c in second),
                    'hyphen': site.pair['hy']['text'],
                    'counted': _first_reason(run, pno, site.pair['hy']),
                    'way': WAY,
                    'font': hidden.basefont,
                    'code': hidden.code,
                    'width': site.width,
                    'was_font': str(site.show.font.get('/BaseFont')).lstrip('/'),
                }
            )
    return out


def _first_reason(run: ApplyRun, pno: int, hyphen: Char) -> str | None:
    """The reason under which op_hyphens left this word as printed, or None when it didn't see it: the report counts each word once."""
    return next(
        (
            why
            for x0, top, why in run.HY_LEFT_AT.get(pno, ())
            if abs(x0 - hyphen['x0']) <= SAME_PLACE and abs(top - hyphen['top']) <= SAME_PLACE
        ),
        None,
    )
