"""apply_joinspace.py: the missing space where two printed lines of a joined heading meet ("Chapter One" | "A Documentary Biography").

A chapter's label, its title and its subtitle become one heading (lib/apply_headings.py op_join, join_labels), and a title may be printed on several
lines. Where no space character stands between two of those lines, a screen reader can read "OneA". The word beside such a place gets a Span with a
spoken text of its own: the same characters and one space ("One "). Nothing else is written, and no AI and no person decides it: a spoken text may
differ from the print in its spaces (sponsor rule 1).

    setup(run)                      before the steps
    op_join_spaces(run, _spec)      plans the Spans, after every other step that plans something over the words of a heading
    drop_moved(run)                 right before the late pass: a heading that later steps changed is left as it is printed
    settle_join_spaces(run)         after the late pass: the record of what was written, and why the other headings were left
    spaces_of_late_labels(run)      after the hidden lines came back: the labels that were joined to their titles only then
    drop_handled(run)               at the very end: only the headings whose words still touch stay in the list of those that were left

- The places are those of spokenwords.touching(), which log_joined_headings() asks too: what is written here and what the report still asks a person to
  check can't disagree. A gap on one line is never such a place.
- All of a heading's places or none: whatever speaks against one of them leaves the heading as it is, with the reason in log['join_spaces']['left'].
- A heading may hold a link (its title leads back to the contents, say): the Span goes inside the Link or beside it, by the same rule as the work order's
  spoken texts (lib/apply_speech.py spoken_link_whole). White space that a
  publisher's Span or mark says over printed white space is no spoken text of its own, and neither are the control characters that such a mark says
  there; such marked content is left alone, too.
- The heading's tag never gets a spoken text: that would hide the languages, links and joined words inside it. These plans are kept in run.JOIN_SPACES
  and not among the work order's spoken texts (run._SP_PENDING), so spoken_whole() can't reach them.
- No language tag and no joined word (a line-end hyphen, a word split inside a line) gives way to a space: a word that one of them covers is not used,
  and the late pass takes these Spans out first when a page doesn't come out right (lib/apply_langsplit.py).
"""

import collections, functools, os, re, tempfile, unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import pikepdf

from lib import (
    gaptext,
    hiddenlines,
    markspeech,
    pdfium_fix,  # noqa: F401  before pypdfium2 opens a file
    plumb_fix,  # noqa: F401  before pdfplumber opens a file
    spokenwords,
)
import pdfplumber
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from lib.apply_forms import elem_of, index_set, kid_for, rewritten_pages, run_at, stream_key
from lib.apply_headings import (
    JOINED_HEADINGS,
    _FinishedWords,
    _form_number,
    _said_in_other_words,
    _tags_above,
    _tags_inside,
    _type_in_the_end,
)
from lib.apply_parts import HEADING_LEVEL
from lib.apply_langsplit import _kid_at
from lib.apply_run import ApplyRun, ok
from lib.apply_speech import SP_WHY, _sp_why, sp_role, spoken_link_whole
from lib.apply_spoken import (
    SOURCE,
    SPACE_LINE,
    forget_plan,
    _blank_edges,
    _hy_invisible,
    _hy_letters,
    _note_why,
    _on,
    plan_spoken_span,
    unwrap_span,
)
from lib.apply_tables import SRC_SHA
from lib.apply_text import GT, desc_runs, run_chars, spoken_matches_print
from lib.apply_tree import (
    CT_SPOKEN,
    S,
    all_elems,
    is_objr,
    kids,
    kids_kept,
    mapped,
    new_elem,
    pt_arr,
    pt_set,
    reindex,
    same,
    set_kids,
)
from lib.joinedheads import few_spaces_measured
from lib.tablereview import intake_record

LOG = 'join_spaces'  # the log's key
OUTCOME = 'join_space'  # and SOURCE, of an entry of log['spoken_text']['items']
# why a heading was left, for the report
FEW_SPACES = "the book's text layer marks few of its word breaks with a space"
NOT_COUNTED = "the spaces in the book's text layer could not be counted"
NO_SPACES = 'its text has no space at all, so one space would not be enough'
NO_HEADING = 'it is not a heading in the end'
OWN_WORDS = 'it has a spoken text or a description, or was given one'
ONE_LINE = 'the words that touch are printed on one line'
UNCERTAIN = 'the signs where its lines meet do not show whether a space belongs there'
IN_USE = 'the words beside the gap have a language tag or a spoken text of their own'
CHANGED = 'a later step changed the heading'
# verify.py looks for the heading by its forms' object numbers, which change when the file is saved: it could not prove the result
IN_A_FORM = 'its text is drawn by a form inside the page'
UNDER_LINK = 'the heading sits inside a link'
HOLDS_AREA = 'the heading holds a link annotation directly'
EMPTY_LINK = 'the heading also holds a link with no words of its own'
NO_CUT = 'the words beside the gap are only a part of their line, and its label came back too late to set them apart'
# tags inside a heading whose words are not simply its own
NOT_TEXT = {'Annot': 'link', 'Figure': 'picture', 'Formula': 'picture', 'Form': 'picture'}
# scripts written without spaces between words, besides Chinese and Japanese (spokenwords.needs_space): Thai to Tibetan, Myanmar, Khmer, Tai
NO_SPACE_SCRIPTS = (
    (0x0E00, 0x0FFF),
    (0x1000, 0x109F),
    (0x1780, 0x17FF),
    (0x1950, 0x19DF),
    (0x1A20, 0x1AAF),
    (0xA9E0, 0xAA7F),
)

NO_LETTER = re.compile(r'\(cid:\d+\)')  # what pdfplumber gives for a sign whose font doesn't say which letter it is

Tag = tuple[int, int]


@dataclass
class _Words:
    """A heading's characters in the order they are read, and the places where its lines touch."""

    chars: list[dict[str, Any]]
    runs: list[tuple]  # (page, stream, MCID) of its marked content
    places: list[spokenwords.Touch]
    finished: bool = (
        False  # read from a saved copy, not from run.PL, which doesn't keep what a mark says (lib/plpages.py)
    )
    white: set[int] = field(default_factory=set)  # _white_marks(): these pieces of marked content never get a Span


@dataclass
class _Carrier:
    """The characters first to last, which get a Span with a space before or after them."""

    first: int
    last: int
    before: bool
    after: bool


@dataclass
class _Plan:
    el: pikepdf.Dictionary
    words: _Words
    spoken: str  # the heading's own characters with the added spaces
    hids: list[int] = field(default_factory=list)  # its planned Spans
    groups: list[dict[str, str]] = field(default_factory=list)
    why: str = ''  # it was given up since


def setup(run: ApplyRun) -> None:
    run.JOIN_SPACES: dict[Tag, _Plan] = {}
    run.JOIN_SPACES_LEFT: list[dict[str, Any]] = []
    run.FEW_SPACES: list[bool | None] = []  # the answer of few_spaces_in_book(), once asked for
    # {a heading that got its label from the hidden lines: the label's marked content} (lib/apply_finish.py)
    run.LATE_LABELS: dict[Tag, set[tuple]] = {}
    run.INTAKE_OF: list[dict[str, Any]] = []  # _intake()'s, the same way


# ------------------------------------------------------------------ does the book use space characters?
def _breaks_in(path: str) -> dict[str, int]:
    """The word breaks of a whole file, as intake.py word_breaks() counts them: those with a space character, and those that PDFium made up from a gap."""
    spaces = made_up = 0
    book = pdfium.PdfDocument(path)
    try:
        for page in book:
            text = page.get_textpage()
            for at in range(pdfium_raw.FPDFText_CountChars(text.raw)):
                if pdfium_raw.FPDFText_GetUnicode(text.raw, at) != 32:
                    continue
                if pdfium_raw.FPDFText_IsGenerated(text.raw, at) == 1:
                    made_up += 1
                else:
                    spaces += 1
    finally:
        book.close()
    return {'space_characters': spaces, 'gaps_only': made_up}


def _intake(run: ApplyRun) -> dict[str, Any]:
    """The intake's record of this very input; {} when there is none."""
    if not run.INTAKE_OF:
        run.INTAKE_OF.append(intake_record(run.SRC, SRC_SHA(run)) or {})
    return run.INTAKE_OF[0]


def few_spaces_in_book(run: ApplyRun) -> bool | None:
    """Whether the input marks fewer than one word break in ten with a space character: by intake's count when it is about this very file, else counted
    here, once. None when it can't be counted, or there is no word break."""
    if not run.FEW_SPACES:
        few = few_spaces_measured(_intake(run))
        if few is None:
            try:
                few = few_spaces_measured({'word_breaks': _breaks_in(run.SRC)})
            except Exception:
                few = None  # the headings keep their rows in the report, with this as the reason
        run.FEW_SPACES.append(few)
    return run.FEW_SPACES[0]


# ------------------------------------------------------------------ which headings, and where
def _page_chars(run: ApplyRun, page: int) -> list[dict[str, Any]]:
    return run.PL.pages[page - 1].chars


def _runs_of(run: ApplyRun, el: pikepdf.Dictionary) -> list[tuple]:
    return desc_runs(run, el, run.eff_pg.get(el.objgen))


def _line_break(run: ApplyRun, tag: pikepdf.Dictionary) -> bool:
    """Whether a tag is a publisher's line break: a Span that is said as white space and prints nothing else."""
    if '/ActualText' not in tag or '/Alt' in tag or '/E' in tag or mapped(run, S(tag)) != 'Span':
        return False
    if not str(tag.ActualText).isspace() or any(True for _tag in _tags_inside(run, tag)):
        return False
    return not any(
        char['text'].strip()
        for page, stream, mcid in _runs_of(run, tag)
        if page
        for char in run.RI.chars_at(page, stream, mcid)
    )


def _speaks(run: ApplyRun, el: pikepdf.Dictionary) -> bool:
    """Whether a heading, a tag around it or one inside it has words of its own. A line break has none, and neither has a Span that this run wrote for a
    word of the heading."""
    if any(key in tag for tag in (el, *_tags_above(run, el)) for key in CT_SPOKEN):
        return True
    return any(
        any(key in tag for key in CT_SPOKEN) and tag.objgen not in run.PAIR_SPANS and not _line_break(run, tag)
        for tag in _tags_inside(run, el)
    )


def _words_of(run: ApplyRun, el: pikepdf.Dictionary) -> _Words:
    runs = desc_runs(run, el, run.eff_pg.get(el.objgen))
    chars, pieces, starts = [], [], False
    breaks = {at for tag in _tags_inside(run, el) if _line_break(run, tag) for at in _runs_of(run, tag)}
    for page, stream, mcid in runs:
        starts = starts or (page, stream, mcid) in run.JOIN_STARTS
        if (page, stream, mcid) in breaks:  # read as white space, whether or not it prints any
            pieces.append(spokenwords.Said(' ', False))
        for char in run.RI.chars_at(page, stream, mcid) if page else ():
            if not char['text']:
                continue
            pieces.append(spokenwords.Said(char['text'], starts, len(chars)))
            chars.append(char)
            starts = False
    return _Words(chars, runs, spokenwords.touching(pieces, chars, functools.partial(_page_chars, run)))


def _no_word_edge(char: str) -> bool:
    """Whether a sign beside a gap leaves it open that a word ends or begins there: a mark over a letter, a script without spaces or one that runs from
    right to left, a control character or one without a meaning that everyone knows."""
    return (
        unicodedata.category(char)[0] in 'CM'
        or char == '\ufffd'
        or unicodedata.bidirectional(char) in ('R', 'AL', 'RLE', 'RLO', 'RLI')
        or any(first <= ord(char) <= last for first, last in NO_SPACE_SCRIPTS)
    )


def _why_link(run: ApplyRun, el: pikepdf.Dictionary) -> str | None:
    """Which link leaves a heading as it is, or None: spoken_link_whole() decides it, and this says what it found, in the same order."""
    if not spoken_link_whole(run, el):
        return None
    if any(mapped(run, S(tag)) == 'Link' for tag in _tags_above(run, el)):
        return UNDER_LINK
    return HOLDS_AREA if any(is_objr(run, kid) for kid in kids(run, el)) else EMPTY_LINK


def _why_left(run: ApplyRun, el: pikepdf.Dictionary, words: _Words) -> str | None:
    """Why no space is written into this heading, or None. Fills in words.white."""
    if _type_in_the_end(run, el, {}) not in HEADING_LEVEL:
        return NO_HEADING
    inside = list(_tags_inside(run, el))
    around = [el, *_tags_above(run, el), *inside]
    if (
        _said_in_other_words(run, el)
        or _speaks(run, el)
        or any(tag.objgen in run._SP_PENDING or tag.objgen in run.SPOKEN_OF for tag in around)
    ):
        return OWN_WORDS
    if why := _why_link(run, el):
        return why
    # a Link that holds words of the heading is fine: the Span goes inside it or beside it, never over its edge
    for tag in inside:
        kind = mapped(run, S(tag))
        if kind != 'Link' and any(is_objr(run, kid) for kid in kids(run, tag)):
            return HOLDS_AREA
        if kind in NOT_TEXT:
            return SP_WHY[NOT_TEXT[kind]]
    pages = {page for page, _stream, _mcid in words.runs}
    if len(pages) != 1 or None in pages:
        return SP_WHY['pages']
    if any(stream is not None for _page, stream, _mcid in words.runs):
        return IN_A_FORM
    page = pages.pop()
    if (white := _white_marks(run, words, page)) is None:
        return OWN_WORDS
    words.white = white
    if _read_anew(run, page):
        return SP_WHY['ocr']
    if run.PL.pages[page - 1].rotation or any(char.get('upright') is False for char in words.chars):
        return SP_WHY['rotated']
    if not any(char['text'].isspace() for char in words.chars):
        return NO_SPACES
    if not all(place.other_line for place in words.places):
        return ONE_LINE
    beside = [(words.chars[at]['text'], side) for place in words.places for at, side in _beside(place)]
    if any(NO_LETTER.fullmatch(text) or _no_word_edge(text[side]) for text, side in beside):
        return UNCERTAIN
    few = few_spaces_in_book(run)
    return NOT_COUNTED if few is None else FEW_SPACES if few else None


def _sayable(chars: Iterable[dict[str, Any]]) -> bool:
    """Whether these printed signs can stand in a spoken text: each has a letter, and none is a control character."""
    return not any(
        NO_LETTER.fullmatch(char['text'])
        or any(unicodedata.category(c)[0] == 'C' or c == '\ufffd' for c in char['text'])
        for char in chars
    )


def _says_blank(said: str) -> bool:
    """Whether a mark's text is white space or control characters alone (a publisher's tab and U+0007). An empty text and an invisible sign with a meaning
    (a soft hyphen, a joiner: Cf) are not."""
    return bool(said) and all(sign.isspace() or unicodedata.category(sign) == 'Cc' for sign in said)


def _white_marks(run: ApplyRun, words: _Words, page: int) -> set[int] | None:
    """The marked content of a heading in which a mark of the page says white space or control characters over printed white space (a
    publisher's tab), or None when a mark on, around or inside the heading gives it any other words, has an /Alt or an /E, or can't be held against
    what it prints."""
    asked = {(None, mcid) for _page, _stream, mcid in words.runs}
    out, found = set(), 0
    try:
        marks = markspeech._marks(run.pages[page - 1])
    except Exception:
        return None
    for mark in marks:
        touched = asked.intersection([*mark.runs, *(one.run for one in mark.within)]) if mark.says else ()
        if not touched:
            continue
        if set(mark.says) != {'/ActualText'} or not _says_blank(mark.says['/ActualText']):
            return None
        found += 1
        out |= {mcid for _stream, mcid in touched}
    if not found:
        return out
    chars = words.chars
    if not words.finished:
        with pdfplumber.open(run.READ, pages=[page]) as book:
            chars = [char for char in book.pages[0].chars if (char.get('mcs'), char.get('mcid')) in asked]
    said = [char for char in chars if char.get('spoken')]
    if any(char['text'].strip() for char in said) or len({char['spoken'][0] for char in said}) != found:
        return None
    return out


def _beside(place: spokenwords.Touch) -> tuple[tuple[int, int], tuple[int, int]]:
    """(character, which end of it) of the two signs that touch at a place."""
    return (place.char - 1, -1), (place.char, 0)


def _read_anew(run: ApplyRun, page: int) -> bool:
    """Whether the page's text was read or corrected since the input's spaces were counted."""
    if page in rewritten_pages(run) or page in run.RESTORED_PAGES or any(at[0] == page for at in run.CORR_RUNS):
        return True
    return page in ((_intake(run).get('ocr') or {}).get('pages_with_ocr_text') or [])


# ------------------------------------------------------------------ which characters carry a space
def _with_spaces(chars: list[dict[str, Any]], places: list[spokenwords.Touch]) -> str:
    """The characters with one space at each place, and nothing else changed."""
    at, out, added = {place.char for place in places}, '', set()
    for n, char in enumerate(chars):
        if n in at:
            added.add(len(out))
            out += ' '
        out += char['text']
    if ''.join(sign for n, sign in enumerate(out) if n not in added) != ''.join(char['text'] for char in chars):
        raise ValueError('the heading would not keep its own characters')
    return out


def _words_apart(
    chars: list[dict[str, Any]], places: list[spokenwords.Touch], page_chars: Any
) -> dict[str, Any] | None:
    """spokenwords.analyse() of the heading with its new spaces, when that finds exactly these places and no other. analyse() compares signs by their
    letters ("ﬁ" is "fi"), so it is given them that way."""
    said = []
    at = {place.char for place in places}
    for n, char in enumerate(chars):
        plain = unicodedata.normalize('NFKC', char['text'])
        said.append(
            (' ' if n in at else '')
            + (plain if len(plain) == len(spokenwords.nf(char['text'])) else spokenwords.nf(char['text']))
        )
    found = spokenwords.analyse(chars, ''.join(said), page_chars)
    if found is None or found['nospace'] or {after for _before, after in found['missing']} != at:
        return None
    return found


def _taken_letters(run: ApplyRun, page: int, runs: set[int]) -> set[tuple[int, int]]:
    """(MCID, index) of every letter in these runs that a language tag or a joined word covers, planned or written on the whole run. The words that wait for
    the late pass's second round count with their whole runs: where in them they stand is worked out again there."""
    out = set()

    def whole(mcid: int) -> set[tuple[int, int]]:
        return {(mcid, n) for n in range(len(run_chars(run, page, mcid)))}

    for mcid in runs:
        if (page, mcid) in run._LANG_UNDO:
            out |= whole(mcid)
        for part in run._LANG_SPLITS.get((page, mcid), []):
            if _on(run, part):
                out |= {(mcid, n) for n in _hy_letters(run, page, mcid, part['first'], part['last'])}
    for phrase in run._LANG_PHRASES + run._HY_PHRASES:
        if phrase['page'] != page or not _on(run, phrase):
            continue
        for mcid, first, last, takes_all in phrase['segs']:
            if mcid in runs:
                out |= whole(mcid) if takes_all else {(mcid, n) for n in range(first, last + 1)}
        for mcid in runs.intersection(phrase['blank']):
            out |= whole(mcid)
    waiting = [seg[0] for place, _why in run.FB['late'] if place['page'] == page for seg in place['segments']]
    for mcid in runs.intersection(waiting):
        out |= whole(mcid)
    return out


class _Heading:
    """What the choice of the characters for its spaces needs of one heading."""

    def __init__(self, run: ApplyRun, words: _Words, found: dict[str, Any]) -> None:
        self.run, self.chars, self.found = run, words.chars, found
        self.page = words.runs[0][0]
        self.breaks = gaptext.breaks(words.chars, functools.partial(_page_chars, run))[1]
        self.where: dict[int, tuple[int, int]] = {}  # id of a character -> (its MCID, its place in it)
        for _page, _stream, mcid in words.runs:
            for n, char in enumerate(run_chars(run, self.page, mcid)):
                self.where[id(char)] = (mcid, n)
        self.white = words.white
        self.owner = {mcid: elem_of(run, self.page, mcid) for _page, _stream, mcid in words.runs}
        self.taken = _taken_letters(run, self.page, {mcid for _page, _stream, mcid in words.runs})

    def ranges(self, place: spokenwords.Touch) -> list[_Carrier]:
        """The characters that could carry the space of a place, the best first: a whole piece of marked content, which needs no cut, then a word."""
        left, right = place.char - 1, place.char
        out = []
        runs = [self.where[id(char)][0] for char in self.chars]
        if runs[left] != runs[right]:
            for at, before in ((left, False), (right, True)):
                own = [n for n, mcid in enumerate(runs) if mcid == runs[at] and self.chars[n]['text'].strip()]
                if own[0 if before else -1] == at:
                    out.append(_Carrier(own[0], own[-1], before, not before))
        for at, before in ((left, False), (right, True)):
            word = self.found['words'][self.found['word'][at]]
            out.append(_Carrier(word[0], word[-1], before, not before))
        return out

    def fits(self, carrier: _Carrier) -> bool:
        """Whether these characters can be read from a spoken text: printed on one line, with no gap among them that a reader takes for a space, no sign
        that a voice may say in another way there, and no language or joined word over them."""
        chars = self.chars[carrier.first : carrier.last + 1]
        if any(self.breaks[carrier.first + 1 : carrier.last + 1]):
            return False
        ink = [char for char in chars if char['text'].strip()]
        if not all(gaptext._same_line(a, b) for a, b in zip(ink, ink[1:])):
            return False
        runs = {self.where[id(char)][0] for char in chars}
        owners = [self.owner[mcid] for mcid in runs]
        if (
            runs & self.white
            or not _sayable(chars)
            or not all(owner is not None and same(owner, owners[0]) for owner in owners)
        ):
            return False  # one Span has one tag above it: it can't reach over the edge of a link
        return self.taken.isdisjoint(self.where[id(char)] for char in ink)


def _choose(heading: _Heading, places: list[spokenwords.Touch]) -> list[_Carrier] | None:
    """One set of characters for each place, no two of them over each other; None when some place has none."""
    chosen: list[_Carrier] = []
    for place in places:
        for one in heading.ranges(place):
            twin = next((c for c in chosen if (c.first, c.last) == (one.first, one.last)), None)
            if twin:  # the word between two places: a space on both its sides
                twin.before, twin.after = twin.before or one.before, twin.after or one.after
                break
            if any(c.first <= one.last and one.first <= c.last for c in chosen) or not heading.fits(one):
                continue
            chosen.append(one)
            break
        else:
            return None
    return sorted(chosen, key=lambda c: c.first)


# ------------------------------------------------------------------ the plan
def _plan_span(run: ApplyRun, og: Tag, plan: _Plan, carrier: _Carrier, tally: collections.Counter) -> str | None:
    """Plans the Span of one carrier; why it can't, or None."""
    page = plan.words.runs[0][0]
    chars = plan.words.chars[carrier.first : carrier.last + 1]
    keys: list[tuple] = []
    for char in chars:
        key = (char['mcid'], char.get('mcs'))
        if not keys or keys[-1] != key:
            keys.append(key)
    if len(set(keys)) != len(keys):
        return SP_WHY['separate']
    owners, forms = [], []
    for mcid, _stream in keys:
        owner, form, why = run_at(run, page, mcid, len(run_chars(run, page, mcid)))
        if owner is None or why:
            return SP_WHY['separate']
        if mcid in _hy_invisible(run, page, form):
            return SP_WHY['ocr']
        owners.append(owner)
        forms.append(form)
    if not all(same(owner, owners[0]) for owner in owners) or len({stream_key(form) for form in forms}) != 1:
        return SP_WHY['separate']
    # a Span that takes in a whole piece of marked content takes the white space at its ends too
    cover = {id(char) for char in chars}
    ends = [''.join(c['text'] for c in _outside(run_chars(run, page, keys[n][0]), cover, n)) for n in (0, -1)]
    printed = ''.join(char['text'] for char in chars)
    spoken = ends[0] + (' ' if carrier.before else '') + printed + (' ' if carrier.after else '') + ends[1]
    if not spoken_matches_print(spoken, chars):
        return SP_WHY['match']
    hid = len(run.HY_CAND)
    run.HY_CAND[hid] = ('heading', page)
    whys: list[str] = []
    form = {'form': GT(run, chars).strip() or printed, 'text': printed, 'spoken': spoken}
    phrase = plan_spoken_span(
        run,
        page,
        hid,
        owners[0],
        keys,
        chars,
        forms[0],
        stream_key(forms[0]),
        {},
        {},
        None,
        functools.partial(_note_why, whys),
        False,
        tally,
        form,
        kind='heading',
        part_extra={'cross': True},
    )
    if phrase is None:
        return {'link': SP_WHY['link'], 'spoken_owner': OWN_WORDS}.get(whys[0] if whys else '', SP_WHY['separate'])
    phrase['element'], phrase['join_space'] = og, True
    plan.hids.append(hid)
    if phrase['case'] is not None:
        return IN_USE  # a language place lies over the word after all: taken back by the caller
    space = 'both' if carrier.before and carrier.after else 'before' if carrier.before else 'after'
    plan.groups.append({'printed': form['form'], 'spoken': spoken, 'space': space})
    return None


def _outside(chars: list[dict[str, Any]], cover: set[int], end: int) -> list[dict[str, Any]]:
    """The white space of a run before (end 0) or after (end -1) the characters of `cover`, when nothing else of the run stands outside them."""
    if not any(_blank_edges(chars, cover)):
        return []
    at = [n for n, char in enumerate(chars) if id(char) in cover]
    return chars[: at[0]] if end == 0 else chars[at[-1] + 1 :]


def _plan_heading(run: ApplyRun, el: pikepdf.Dictionary, words: _Words) -> str | None:
    """Plans every space of one heading, or none; why not, or None."""
    spoken = _with_spaces(words.chars, words.places)
    if any(id(char) not in {id(c) for c in run_chars(run, char['pg'], char['mcid'])} for char in words.chars):
        return SP_WHY['separate']
    found = _words_apart(words.chars, words.places, functools.partial(_page_chars, run))
    if found is None or not spoken_matches_print(spoken, words.chars):
        return SP_WHY['match']
    carriers = _choose(_Heading(run, words, found), words.places)
    if carriers is None:
        return IN_USE
    plan, tally = _Plan(el, words, spoken), collections.Counter()
    for carrier in carriers:
        if why := _plan_span(run, el.objgen, plan, carrier, tally):
            forget_plan(run, plan.hids, why)
            return why
    run.JOIN_SPACES[el.objgen] = plan
    return None


def op_join_spaces(run: ApplyRun, _spec: Any) -> None:
    """Plans the missing spaces of every joined heading. Runs on every book, after the steps that give words a language or a spoken text; writes nothing."""
    if not run.JOIN_LINES:
        return
    with kids_kept(run):
        reindex(run)
        for el in [el for el, _parent in all_elems(run) if el.objgen in run.JOIN_LINES]:
            page, planned = run.eff_pg.get(el.objgen), len(run.HY_CAND)
            try:
                words = _words_of(run, el)
                if not words.places:
                    continue
                page = next((at for at, _stream, _mcid in words.runs if at), page)
                why = _why_left(run, el, words) or _plan_heading(run, el, words)
            except Exception as e:
                why = _failed(run, el, e)
                forget_plan(run, [hid for hid in run._HY_BY if hid >= planned], why)
                run.JOIN_SPACES.pop(el.objgen, None)
            if why:
                _leave(run, el.objgen, page, why)


def _leave(run: ApplyRun, og: Tag, page: int | None, why: str) -> None:
    run.JOIN_SPACES_LEFT.append({'obj': f'{og[0]} {og[1]}', 'page': page, 'why': why})


# ------------------------------------------------------------------ around the late pass
def drop_moved(run: ApplyRun) -> None:
    """A heading that a step since the plan moved apart, put under a link or gave words of its own is left: before the late pass writes anything."""
    for og, plan in run.JOIN_SPACES.items():
        if not plan.why and (why := _changed(run, plan)):
            plan.why = why
            forget_plan(run, plan.hids, why)


def _changed(run: ApplyRun, plan: _Plan) -> str | None:
    el = plan.el
    if el.objgen not in run.parent_of:
        return CHANGED
    if _speaks(run, el):
        return OWN_WORDS
    if why := _why_link(run, el):
        return why
    if desc_runs(run, el, run.eff_pg.get(el.objgen)) != plan.words.runs:
        return CHANGED
    for hid in plan.hids:
        phrase = run._HY_BY[hid]
        if not all(same(elem_of(run, phrase['page'], mcid), phrase['owner']) for mcid, *_ in phrase['segs']):
            return CHANGED
    return None


def _as_read(run: ApplyRun, plan: _Plan) -> str:
    """How the finished heading reads: its characters, with the words that the late pass gave a spoken text (these Spans, a joined line end, a word split
    inside a line) as that has them. verify.py reads the PDF and compares."""
    said: dict[int, str] = {}
    for hid in sorted(run.HY_DONE):
        phrase = run._HY_BY[hid]
        if phrase['page'] != plan.words.runs[0][0]:
            continue
        inside = [mcid for runs in phrase['children'].values() for mcid in runs] + list(phrase['blank'])
        covered = [char for mcid in inside for char in run_chars(run, phrase['page'], mcid)]
        for mcid, first, last, takes_all in phrase['segs']:
            chars = run_chars(run, phrase['page'], mcid)
            covered += chars if takes_all else chars[first : last + 1]
        said.update((id(char), '') for char in covered)
        first = min(covered, key=lambda char: _order(plan.words.chars, char))
        said[id(first)] = phrase['spoken']
    return ''.join(said.get(id(char), char['text']) for char in plan.words.chars)


def _order(chars: list[dict[str, Any]], char: dict[str, Any]) -> int:
    return next((n for n, one in enumerate(chars) if one is char), len(chars))


def settle_join_spaces(run: ApplyRun) -> None:
    """What the late pass made of the plans. A heading with all its spaces is listed with the spoken texts, where verify.py reads it back; one that lacks
    any of them loses the others too, and so does one whose record can't be made. When they can't be taken out, nothing may be published
    (hiddenlines.HalfWritten)."""
    written = 0
    for og, plan in run.JOIN_SPACES.items():
        page, why, item = plan.words.runs[0][0], plan.why, None
        if not why and all(hid in run.HY_DONE for hid in plan.hids):
            try:
                item = _item_of(run, plan, page)
            except Exception as e:
                why = _failed(run, plan.el, e)
        if item is not None:
            written += 1
            run._SP_EL[item['obj']] = plan.el
            run.SPOKEN['items'].append(item)
            continue
        why = why or _sp_why(next((run.HY_OFF[hid] for hid in plan.hids if hid in run.HY_OFF), None))
        spans = [run._HY_BY[hid]['span'] for hid in plan.hids if hid in run.HY_DONE]
        try:
            for span in spans:
                if span in run.WROTE:  # else it was taken out already
                    unwrap_span(run, span, why)
        except Exception as e:
            raise hiddenlines.HalfWritten(
                f'the spaces of a joined heading could not be taken back ({type(e).__name__}: {e})'
            ) from e
        _leave(run, og, page, why)
    order = {el.objgen: n for n, (el, _parent) in enumerate(all_elems(run))}
    left = sorted(run.JOIN_SPACES_LEFT, key=lambda row: order.get(tuple(map(int, row['obj'].split())), len(order)))
    if written or left:
        run.log[LOG] = {'written': written, 'left': left}


def _item_of(run: ApplyRun, plan: _Plan, page: int) -> dict[str, Any]:
    return {
        'obj': _name(plan.el),
        'page': page,
        'role': sp_role(run, plan.el),
        'printed': GT(run, plan.words.chars),
        'spoken': _as_read(run, plan),
        'outcome': OUTCOME,
        'source': SOURCE,
        'groups': plan.groups,
    }


def _name(el: pikepdf.Dictionary) -> str:
    return f'{el.objgen[0]} {el.objgen[1]}'


def _failed(run: ApplyRun, el: pikepdf.Dictionary, e: Exception) -> str:
    """The error in the log of what failed; why the heading was left."""
    run.log['failed'].append({'op': f'{LOG} {el.objgen}', 'error': f'{type(e).__name__}: {e}'[:300]})
    return SP_WHY['other']


def drop_handled(run: ApplyRun) -> None:
    """After the finished headings were read: a heading that was left but has every space in the end (from the work order's spoken text, say) needs no
    word in the report."""
    rows = run.log.get(LOG)
    if not rows or JOINED_HEADINGS not in run.log:
        return
    touching = {row['obj'] for row in run.log[JOINED_HEADINGS] if row['touching']}
    rows['left'] = [row for row in rows['left'] if row['obj'] in touching]
    if not rows['written'] and not rows['left']:
        del run.log[LOG]


# ------------------------------------------------------------------ labels that were joined after the late pass
class _LateHeading:
    """What the choice needs of a heading whose label came back from the hidden lines at the end of the run. The late pass is over, so no marked content
    is cut any more: only a whole piece of it can carry a space. The label is one, but verify.py wants a line that was given back read by its own words,
    so the space goes before the title."""

    def __init__(self, run: ApplyRun, el: pikepdf.Dictionary, finished: _FinishedWords) -> None:
        self.run, self.el = run, el
        self.pieces, chars = finished._pieces(el)
        self.runs = desc_runs(run, el, run.eff_pg.get(el.objgen))
        places = spokenwords.touching(self.pieces, chars, finished._chars)
        self.words = _Words(chars, self.runs, places, finished=True)
        self.breaks = gaptext.breaks(chars, finished._chars)[1]
        self.of: dict[int, int] = {}  # id of a character -> the place of its marked content in self.runs
        for n, (page, stream, mcid) in enumerate(self.runs):
            for char in finished.runs.get((page, _form_number(run.pdf, stream), mcid), ()) if page else ():
                self.of[id(char)] = n

    def text(self, spaces: bool) -> str:
        """The heading as it reads, with a space at each of its places if it got them."""
        out, at = ''.join(piece.text for piece in self.pieces), [place.at for place in self.words.places]
        ends = [0, *at, len(out)]
        return (' ' if spaces else '').join(out[a:b] for a, b in zip(ends, ends[1:]))

    def _free(self, n: int) -> bool:
        """Whether a piece of marked content is not the label's, and has no language and no spoken text from a tag inside the heading."""
        page, _stream, mcid = self.runs[n]
        tag = run_at(self.run, page, mcid)[0]
        if mcid in self.words.white or self.runs[n] in self.run.LATE_LABELS[self.el.objgen]:
            return False
        while tag is not None and tag.objgen != self.el.objgen:
            if any(key in tag for key in (*CT_SPOKEN, '/Lang')):
                return False
            tag = self.run.parent_of.get(tag.objgen)
        return tag is not None

    def carriers(self) -> list[_Carrier] | None:
        """One whole piece of marked content for each place, all on one line; None when some place has none."""
        chars, chosen = self.words.chars, {}
        for place in self.words.places:
            for at, before in ((place.char - 1, False), (place.char, True)):
                n = self.of.get(id(chars[at]))
                own = [i for i, char in enumerate(chars) if self.of.get(id(char)) == n]
                ink = [chars[i] for i in own if chars[i]['text'].strip()]
                if (
                    n is not None
                    and own[0 if before else -1] == at
                    and own == list(range(own[0], own[-1] + 1))
                    and not any(self.breaks[own[0] + 1 : own[-1] + 1])
                    and all(gaptext._same_line(a, b) for a, b in zip(ink, ink[1:]))
                    and _sayable(chars[i] for i in own)
                    and self._free(n)
                ):
                    one = chosen.setdefault(n, _Carrier(own[0], own[-1], False, False))
                    one.before, one.after = one.before or before, one.after or not before
                    break
            else:
                return None
        return list(chosen.values())


def spaces_of_late_labels(run: ApplyRun) -> None:
    """The chapter labels that apply_finish.join_restored_labels() put before their titles: the space between the two, by the same rules as every other. The
    late pass had written its Spans by then, so this one goes into the tag tree alone, over the title's first piece of marked content."""
    if not run.LATE_LABELS:
        return
    reindex(run)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'now.pdf')
        run.pdf.save(path)
        with pikepdf.open(path) as pdf, pdfplumber.open(path) as book:
            finished = _FinishedWords(run, pdf, book)
            read = [
                _LateHeading(run, run.pdf.get_object(tag), finished) for tag in run.LATE_LABELS if tag in run.parent_of
            ]
    for heading in read:
        _settle_late(run, heading)


@dataclass
class _LateSpan:
    """One Span that is ready to be written: everything it needs was found before the first change."""

    page: int
    mcid: int
    owner: pikepdf.Dictionary  # the tag that holds the marked content now
    at: int  # its place among that tag's children
    slots: pikepdf.Array  # the page's entry in the index of the tags
    printed: str
    spoken: str
    space: str


def _late_spans(run: ApplyRun, heading: _LateHeading) -> tuple[list[_LateSpan], str | None]:
    """The Spans of all of a heading's places, or none and why. Changes nothing."""
    words = heading.words
    if not words.places:
        return [], None
    if why := _why_left(run, heading.el, words):
        return [], why
    carriers = heading.carriers()
    if carriers is None:
        return [], NO_CUT
    if not spoken_matches_print(_with_spaces(words.chars, words.places), words.chars):
        return [], SP_WHY['match']
    spans = [_late_span(run, heading, carrier) for carrier in carriers]
    ready = [span for span in spans if span is not None]
    if len(ready) != len(spans) or len({(span.page, span.mcid) for span in ready}) != len(spans):
        return [], SP_WHY['other']
    return ready, None


def _late_span(run: ApplyRun, heading: _LateHeading, carrier: _Carrier) -> _LateSpan | None:
    """None when the tag tree or its index is not as the write needs it: one tag holds the marked content, directly, and the page has its entry in the
    index. An entry that is empty or names another tag is no reason: the Span takes that place, and fix_parenttree() goes over all of them later."""
    page, stream, mcid = heading.runs[heading.of[id(heading.words.chars[carrier.first])]]
    printed = ''.join(char['text'] for char in heading.words.chars[carrier.first : carrier.last + 1])
    owner, form, why = run_at(run, page, mcid)
    if owner is None or why or form is not None or stream is not None:
        return None
    at = _kid_at(run, {}, page, owner, mcid, None)
    slots = pt_arr(run, page)
    if at is None or not isinstance(slots, pikepdf.Array):
        return None
    if mcid < len(slots) and slots[mcid] is not None and not isinstance(slots[mcid], pikepdf.Dictionary):
        return None
    spoken = (' ' if carrier.before else '') + printed + (' ' if carrier.after else '')
    space = 'both' if carrier.before and carrier.after else 'before' if carrier.before else 'after'
    return _LateSpan(page, mcid, owner, at, slots, printed, spoken, space)


class _Before:
    """What the write of one heading changes, as it was: the children of the tags that hold its words, the index of the tags, and the records."""

    def __init__(self, run: ApplyRun, heading: _LateHeading, spans: list[_LateSpan]) -> None:
        self.run, self.name = run, _name(heading.el)
        self.children = {span.owner.objgen: (span.owner, kids(run, span.owner)) for span in spans}
        # a page's list once, with its length: a write past its end makes it longer
        self.slots = {(span.page, span.mcid): (span.slots, _slot(span.slots, span.mcid)) for span in spans}
        self.lengths = {span.page: (span.slots, len(span.slots)) for span in spans}
        self.tree = self._tree()
        self.items = [(item, dict(item)) for item in run.SPOKEN['items']]
        self.written, self.pair_spans = list(run.SPOKEN['written']), set(run.PAIR_SPANS)
        self.tag = run._SP_EL.get(self.name)
        self.log = {key: run.log[key] for key in ('spoken_text', LOG) if key in run.log}
        self.counted = run.log['applied'].get(SPACE_LINE)

    def _tree(self) -> list[Any]:
        """The changed part of the tag tree and of its index, to compare."""
        children = [[_as_text(kid) for kid in kids(self.run, tag)] for tag, _was in self.children.values()]
        return [children, [[_as_text(slot) for slot in slots] for slots, _length in self.lengths.values()]]

    def undo(self) -> None:
        """Everything as it was. Raises when it isn't."""
        run = self.run
        for tag, was in self.children.values():
            set_kids(run, tag, was)
        for (_page, mcid), (slots, was) in self.slots.items():
            if mcid < len(slots):
                slots[mcid] = was
        for slots, length in self.lengths.values():
            while len(slots) > length:
                del slots[len(slots) - 1]
        reindex(run)  # run.owner, run.parent_of and run.eff_pg, from the tree
        run.PAIR_SPANS.clear()
        run.PAIR_SPANS.update(self.pair_spans)
        run.SPOKEN['written'][:] = self.written
        for item, was in self.items:
            item.clear()
            item.update(was)
        run.SPOKEN['items'][:] = [item for item, _was in self.items]
        run._SP_EL.pop(self.name, None)
        if self.tag is not None:
            run._SP_EL[self.name] = self.tag
        for key in ('spoken_text', LOG):
            run.log.pop(key, None)
        run.log.update(self.log)
        run.log['applied'].pop(SPACE_LINE, None)
        if self.counted is not None:
            run.log['applied'][SPACE_LINE] = self.counted
        if self._tree() != self.tree:
            raise RuntimeError('the tags are not as they were')


def _slot(slots: pikepdf.Array, mcid: int) -> Any:
    return slots[mcid] if mcid < len(slots) else None


def _as_text(value: Any) -> Any:
    """A child of a tag, or an entry of the index, to compare: a tag by its object number."""
    if not isinstance(value, pikepdf.Object):
        return value
    return value.objgen if value.is_indirect else value.unparse()


def _settle_late(run: ApplyRun, heading: _LateHeading) -> None:
    """All the spaces of one heading with their record, or none: an error in the middle puts everything back. When even that fails, the open PDF can't be
    trusted any more (hiddenlines.HalfWritten), and apply.py stops without a result."""
    try:
        spans, why = _late_spans(run, heading)
        before = _Before(run, heading, spans)
    except Exception as e:
        spans, why = [], _failed(run, heading.el, e)
    if spans:
        try:
            _record_late(run, heading, [_write_late(run, span) for span in spans])
            return
        except Exception as e:
            try:
                before.undo()
            except Exception as again:
                raise hiddenlines.HalfWritten(
                    f'a joined heading got only a part of its missing spaces ({type(e).__name__}: {e}), and they could not be taken back '
                    f'({type(again).__name__}: {again})'
                ) from e
            why = _failed(run, heading.el, e)
    _record_late(run, heading, [])
    if why:
        rows = run.log.setdefault(LOG, {'written': 0, 'left': []})
        page = next((at for at, _stream, _mcid in heading.words.runs if at), None)
        rows['left'] = sorted(
            [*rows['left'], {'obj': _name(heading.el), 'page': page, 'why': why}], key=lambda row: row['page'] or 0
        )


def _record_late(run: ApplyRun, heading: _LateHeading, groups: list[dict[str, str]]) -> None:
    """The heading's entry among the spoken texts, where verify.py reads it back: a new one when its first spaces were written now. One that it had from
    the late pass begins with the label from now on, with or without a space."""
    el, words, name = heading.el, heading.words, _name(heading.el)
    item = next((it for it in run.SPOKEN['items'] if it['obj'] == name), None)
    if item is None and not groups or item is not None and item.get('source') != SOURCE:
        return
    runs = desc_runs(run, el, run.eff_pg.get(el.objgen))
    now = {
        'printed': GT(run, words.chars),
        'spoken': heading.text(bool(groups)),
        'groups': groups + (item['groups'] if item else []),
        'S': S(el),
        'role': sp_role(run, el),
        'keys': [[at, stream[0] if isinstance(stream, tuple) else stream, mcid] for at, stream, mcid in runs],
    }
    if item is not None:
        item.update(now)
        return
    page = next((at for at, _stream, _mcid in words.runs if at), None)
    item = {'obj': name, 'page': page, 'outcome': OUTCOME, 'source': SOURCE, 'groups': []}
    run._SP_EL[name] = el
    run.SPOKEN['items'].append({**item, **now})
    run.log['spoken_text'] = run.SPOKEN  # spoken_finish() takes it out of the log of a book without any
    rows = run.log.get(LOG) or {'written': 0, 'left': []}
    run.log[LOG] = {**rows, 'written': rows['written'] + 1}


def _write_late(run: ApplyRun, one: _LateSpan) -> dict[str, str]:
    """The Span of one piece of marked content, at its place in the tag tree. The page's content stays as it is."""
    page, mcid, owner = one.page, one.mcid, one.owner
    inside = kids(run, owner)
    span = new_elem(
        run,
        'Span',
        owner,
        [kid_for(run, page, mcid, None, inside[one.at])],
        pg=page,
        ActualText=pikepdf.String(one.spoken),
    )
    inside[one.at] = span
    set_kids(run, owner, inside)
    pt_set(run, page, mcid, span, None)
    index_set(run, page, mcid, span, None)
    run.eff_pg[span.objgen], run.parent_of[span.objgen] = page, owner
    run.PAIR_SPANS.add(span.objgen)
    run.SPOKEN['written'].append(
        {
            'page': page,
            'mcids': [mcid],
            'spoken': one.spoken,
            'text': one.printed.strip(),
            'parent_type': S(owner),
            'case': None,
            'source': SOURCE,
        }
    )
    ok(run, SPACE_LINE)
    return {'printed': one.printed.strip(), 'spoken': one.spoken, 'space': one.space}
