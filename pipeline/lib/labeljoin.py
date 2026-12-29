"""lib/labeljoin.py: a chapter's label that stands alone above its title is joined to it, without a decision of the AI. No PDF library, no model.

"CHAPTER 3" is often a paragraph of its own, directly above the heading "The Harbor". A screen reader that goes from heading to heading then never says which
chapter it is in. When nothing speaks against it, the label becomes the start of the heading: "CHAPTER 3 The Harbor". The words never change.

    is_label(text), is_title(text)      what a label and a title are here: stricter than lib/joinheads.py, since nobody asked for this pair
    whole_labels(pages, owner_of)       lib/structrows.py: the printed label lines that are all their tag says
    named_in(order)                     which decisions of a work order name which tag
    top_lines(pages)                    the first printed lines of every page, for the running heads
    why_not(pair, book)                 the first reason that speaks against a pair, or None. lib/joinheads.py's plan() has the last word on each
    log_refused(log, …)                 a pair that was not joined, counted in the log's `label_joins`; it is no rejected decision

apply.py asks twice: for the labels that have a tag from the start, after the AI's own `join` rows (lib/apply_headings.py), and for those that it gave back
from the hidden lines (lib/apply_finish.py). Each pair joined is a row of the log's `joined` with 'auto': True and its 'source', TAG or RESTORED.

A person can keep a pair apart: the work order's `keep_apart`, [{'page', 'text', 'into', 'by', 'on'}], names the label by its page and its words, and the title
it was chosen for. A label that stands above another title is a new pair. The AI never writes an entry (lib/workorder_check.py).

    faulty(it)                          why an entry can't be used, or ''
    kept_apart(order)                   {(page, the label's letters): the title} of the entries that can
    other_title(order, page, …)         the title that a choice was made for, when the label stands above another one now
    shown(log), late(record)            the pairs of an apply.py log, and those of a finished run that the review's own check can't show
    offers(found, wo, late)             the pairs as the review page shows them: joined ('automatic') or kept apart ('separate')
    addable(offered, labels)            offers() in the shape of review/core.py's addable()
    add(wo, t, v, reviewer)             one choice into the work order. Returns why it is refused, or None
    keep_good(wo, last, drop)           drops every entry that names no label of the PDF
    check_orders(wo, adds, drop)        drops every entry that isn't a current offer with a name
    carry(entries, shift, now, before)  the entries for a PDF edited by hand, by the labels that lib/labelplaces.py finds in it
"""

import collections
import datetime
import functools
import hashlib
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from lib import joinheads, notelines, oddlines, runheads, scantables

RESTORE_LOG = 'restored_hidden_lines'  # lib/restoreline.py's LOG, by its words: that file needs PDF libraries

KEY, KIND = 'keep_apart', 'label_join'
LOG = 'label_joins'  # in apply.py's log: the pairs that were not joined
TAG, RESTORED = 'tag', 'restored'  # where the label's tag comes from
JOIN, SEPARATE = 'join', 'separate'  # a choice

NAMES = 'chapter|part|appendix|book|section|unit|volume'
WORDS = '|'.join(oddlines.WORDS)
LABEL = re.compile(
    rf'(?P<name>{NAMES})\s+(?:(?P<word>{WORDS})|(?P<figures>\d{{1,3}})|(?P<letters>[a-z]{{1,7}}))[.:]?', re.I
)
STARTS = re.compile(rf'(?:{NAMES})\s+(?:(?:{WORDS})\b|\d|[ivxl]+\b|[a-z](?:[.:)]|\s*[—–-]|$))', re.I)

ABOVE = 0.25  # of the page: a label further than this above the heading is no part of it
OVER = (
    0.35  # of the label's height: how far the two boxes may run into each other (OCR gives each word a box of its own)
)
TOP_LINES, TOP_SHARE = 3, 0.25  # a running head is one of the first lines of a page, in its upper part

NO_LABEL = 'the line is more than a chapter label'
NO_TITLE = 'the heading has no title of its own words'
SECTION = 'the heading names a section, such as “Bibliography” or “Notes”, that is found by these words alone'
KEPT = 'a person chose to keep the two apart'
NAMED = 'a decision of the work order names one of the two'
SPOKEN = 'the heading has a spoken text of its own'
HIDDEN = 'a hiding rule of the work order names the label'
RUNNING = 'the same words are at the top of another page, so the label may be a running head'
HEAD_RUNNING = 'the heading may be a running head'
PART_OF_THE_BOOK = 'the page belongs to the contents, the notes or the index'
CONTAINER = 'one of the two is part of a table, a list, a note, a contents entry or a picture'
CIRCLE = 'the role map leads a tag around or inside the two back to itself, so its type is not known'
LINKED = 'the label is a link'
SPOKEN_LABEL = 'the text of the label is read by other words than it prints'
TWICE = 'the page has the same label twice'
NO_PLACE = 'the printed place of one of the two is not known'
NOT_ABOVE = 'the label is not printed directly above the heading'
COLUMN = 'the two do not stand in one column'
TEXT_BETWEEN = 'other text is printed between the two'
UNREAD = 'the words of one of the two were not found on the page itself'
UNKNOWN = 'not a chapter label that this review offered'
NOBODY = 'no name is given for who chose this'
OTHER_TITLE = 'the label is directly above other words than the title it was kept separate from'
NOT_THERE = 'the label was not found on its page of the edited PDF'
SEVERAL = 'the edit changed how many times the PDF has this label and title'
UNREADABLE = 'the edited PDF could not be read again to look for the label'

FREE = {('retype', 'obj'), ('headings_kept',)}  # what a decision may say of the heading: its level
SILENT = {'deferrals', 'notes_for_reviewer', 'join'}  # read apart: why_not() asks for the AI's joins by themselves
OBJ = re.compile(r'\d+ \d+')


def bare(text: Any) -> str:
    """The letters and figures that two readings of one line share, whatever their spaces and capitals."""
    return ''.join(str(text or '').split()).casefold()


def is_label(text: str) -> bool:
    """Whether a text is only the label of a chapter or another division: "CHAPTER 3", "Part Two", "Appendix A", "Book IV." """
    words = ' '.join(str(text or '').split())
    found = LABEL.fullmatch(words)
    if not found or not words[0].isupper():
        return False
    letters = found['letters']
    if letters is None:
        return True
    if letters == letters.upper() and len(letters) == 1:
        return True
    value = runheads.value(letters)
    return (
        letters in (letters.upper(), letters.lower())
        and value is not None
        and oddlines.roman(value[1]) == letters.casefold()
    )


def is_title(text: str) -> bool:
    """Whether a heading has words of its own, and doesn't begin with a label already."""
    words = ' '.join(str(text or '').split())
    return bool(re.search(r'[^\W\d_]{2}', words)) and not joinheads.is_label(words) and not STARTS.match(words)


# ------------------------------------------------------------------ the report's list of labels apart from their titles
def _owners(page: int, line: dict[str, Any] | Sequence[Any], owner_of: Callable[[int, Any, Any], Any]) -> set[Any]:
    runs = line['runs'] if isinstance(line, dict) else line[0]
    found = (owner_of(page, stream, mcid) for stream, mcid, hidden in runs if mcid is not None and not hidden)
    return {_name(owner) for owner in found if owner is not None}


def _name(owner: Any) -> Any:
    """What tells one tag from another: its number in the file, or itself."""
    number = getattr(owner, 'objgen', None)
    return number if number and number != (0, 0) else owner if isinstance(owner, (str, int, tuple)) else id(owner)


def whole_labels(
    pages: Sequence[dict[str, Any]], owner_of: Callable[[int, Any, Any], Any]
) -> Iterator[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]]:
    """(the page, the label's line, the line below it) of every printed line that is only a label and all that its tag says. "Part II." can also be the last
    line of a paragraph: another line, on this page or on the one before or after it, then belongs to the same tag. pages: lib/structrows.py's page_entry()."""
    at = {page['page']: page for page in pages}
    for page in pages:
        for line, below in page['labels']:
            if below is None:
                continue
            mine = _owners(page['page'], line, owner_of)
            near = [(page['page'], x) for x in page.get('lines') or []]
            itself = next((i for i, (_page, x) in enumerate(near) if list(x[0]) == list(line['runs'])), None)
            if itself is not None:
                del near[itself]  # only once: a second line with the same marked content is more of the same tag
            for number in (page['page'] - 1, page['page'] + 1):
                near += [(number, x) for x in (at.get(number) or {}).get('lines') or []]
            if not any(mine & _owners(number, x, owner_of) for number, x in near):
                yield page, line, below


# ------------------------------------------------------------------ which pairs
@dataclass(frozen=True)
class Pair:
    """A paragraph and the heading that is read right after it, as they stand when the step runs."""

    page: int
    label: joinheads.Piece
    title: joinheads.Piece
    names: tuple[str, str]  # the two tags as a work order names them: "12 0"
    styles: tuple[str, str]  # what the PDF calls them
    height: float  # of the visible page
    type_now: str = 'P'  # the label's type before the order's decisions about types
    contained: bool = False  # whether a table, a list, a note, a contents entry or a picture holds one of the two
    decided: bool = (
        False  # whether an earlier step gave one of the two its type, or kept it readable, because someone decided so
    )
    link: bool = False  # whether the label is, or holds, a link
    spoken: bool = False  # whether the heading, or a tag around it, is read by other words than its own
    hidden: bool = False  # whether a hiding rule of the work order names the label
    head_running: bool = False  # whether the heading looks like a running head of a scan
    text_between: bool = False  # whether other text is printed between the two
    unread: bool = False  # whether the printed characters of one of the two were not all found on the page itself
    circular: bool = False  # whether the type of a tag around or inside the two can't be told


@dataclass(frozen=True)
class Book:
    """What a pair is held against."""

    order: dict[str, Any]
    tops: dict[int, list[list[str]]] = field(default_factory=dict)  # top_lines()
    other_parts: Callable[[int], bool] = (
        lambda page: False
    )  # whether a page belongs to the contents, the notes or the index
    twice: frozenset[tuple[int, str]] = frozenset()  # the labels that stand on their page more than once

    @functools.cached_property
    def named(self) -> dict[str, set[tuple[str, ...]]]:
        return named_in(self.order)

    @functools.cached_property
    def apart(self) -> dict[tuple[int, str], str]:
        return kept_apart(self.order)


def named_in(order: Any) -> dict[str, set[tuple[str, ...]]]:
    """{a tag, as "12 0": the decisions that name it, each as its keys}, over the whole work order but its notes for a person."""
    out: dict[str, set[tuple[str, ...]]] = {}
    waiting = [((key,), value) for key, value in order.items() if key not in SILENT] if isinstance(order, dict) else []
    while waiting:
        keys, value = waiting.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                waiting.append(
                    (keys, key) if isinstance(key, str) and OBJ.fullmatch(key) else ((*keys, str(key)), item)
                )
        elif isinstance(value, list):
            waiting += [(keys, item) for item in value]
        elif isinstance(value, str) and OBJ.fullmatch(value):
            out.setdefault(value, set()).add(keys)
    return out


def _rows(order: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = order.get(key)
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _decided(pair: Pair, book: Book) -> bool:
    """Whether the work order says something about one of the two that a join would undo, or that a join could make untrue."""
    order = book.order
    if pair.decided or book.named.get(pair.names[0]) or book.named.get(pair.names[1], set()) - FREE:
        return True
    if any(name in (row.get('obj'), row.get('into')) for row in _rows(order, 'join') for name in pair.names):
        return True
    for row in _rows(order, 'merges'):
        styles = {row.get('style'), *(row.get('with') if isinstance(row.get('with'), list) else [])}
        if styles & set(pair.styles):
            return True
    if any(row.get('page') == pair.page for row in _rows(order, 'move_text')):
        return True
    words = {bare(pair.label.text), bare(pair.title.text)}
    return any(row.get('page') == pair.page and bare(row.get('text')) in words for row in _rows(order, 'rule_headings'))


def top_lines(pages: Sequence[Any]) -> dict[int, list[list[str]]]:
    """{page: the words of each of its first lines}, also of those that screen readers skip. pages: lib/plpages.py's."""
    out = {}
    for number, page in enumerate(pages, 1):
        upper, lower = page.vis[1], page.vis[3]
        near = [c for c in page.chars if c['top'] < upper + TOP_SHARE * (lower - upper)]
        words = scantables.page_words(near, page.vis, hidden=True)
        lines = scantables.lines_of(words)[0] if words else []
        out[number] = [[w[4] for w in line['w']] for line in lines[:TOP_LINES]]
    return out


def _on_top(text: str, page: int, tops: dict[int, list[list[str]]]) -> bool:
    """Whether another page has this label among its first lines, on one line or more, alone or beside its page number. A running head is printed alike from
    page to page, so its capitals count: "CHAPTER 1" above a title is not the "26 Chapter 1" of the pages after it."""

    def letters(words: Iterable[str]) -> str:
        return ''.join(''.join(words).split()).rstrip('.:')

    wanted = letters([text])
    for number, lines in tops.items():
        if number == page:
            continue
        together = notelines.over_lines(text, [' '.join(words) for words in lines])
        for words in [*lines, *(read.split() for read in together)]:
            readings = [words]
            if len(words) > 2:
                readings += [words[1:]] if runheads.value(words[0]) else []
                readings += [words[:-1]] if runheads.value(words[-1]) else []
            if any(letters(reading) == wanted for reading in readings):
                return True
    return False


def _printed_apart(pair: Pair) -> str | None:
    """Why the label is not printed as the line above the heading."""
    label, title = pair.label.box, pair.title.box
    if label is None or title is None:
        return NO_PLACE
    space = title[1] - label[3]
    if space < -OVER * (label[3] - label[1]) or label[1] >= title[1] or space > ABOVE * pair.height:
        return NOT_ABOVE
    if not joinheads.in_one_column(pair.label, pair.title):
        return COLUMN
    return TEXT_BETWEEN if pair.text_between else None


def names_a_section(title: str) -> bool:
    """Whether later steps know a section by this heading alone: a bibliography, an index, a chapter's notes, or what follows them. "Appendix B Bibliography"
    would be none to them, and the entries below it would get no tags."""
    return notelines.section_head(title) or notelines.chapter_level('', title)


def why_not(pair: Pair, book: Book) -> str | None:
    """The first reason that speaks against joining a pair by rule, or None."""
    key = (pair.page, bare(pair.label.text))
    if pair.unread:
        return UNREAD
    if pair.type_now != 'P' or pair.label.kind != 'P' or not is_label(pair.label.text):
        return NO_LABEL
    if not joinheads.HEADING.fullmatch(pair.title.kind) or not is_title(pair.title.text):
        return NO_TITLE
    if names_a_section(pair.title.text):
        return SECTION
    if key in book.apart and same_title(book.apart[key], pair.title.text):
        return KEPT
    checks = (
        (key in book.twice, TWICE),
        (book.other_parts(pair.page), PART_OF_THE_BOOK),
        (pair.circular, CIRCLE),
        (pair.contained, CONTAINER),
        (pair.link, LINKED),
        (pair.spoken, SPOKEN),
        (pair.names[1] in {row.get('obj') for row in _rows(book.order, 'actual_text')}, SPOKEN),
        (_decided(pair, book), NAMED),
        (pair.hidden, HIDDEN),
        (pair.head_running, HEAD_RUNNING),
    )
    why = next((reason for against, reason in checks if against), None) or _printed_apart(pair)
    return why or (RUNNING if _on_top(pair.label.text, pair.page, book.tops) else None)


def spot(char: dict[str, Any]) -> tuple[str, float, float]:
    """A character by what it is and where it stands: the same in two readings of a page."""
    return char['text'], round(char['x0'], 1), round(char['top'], 1)


def between(
    chars: Iterable[dict[str, Any]], label: joinheads.Piece, title: joinheads.Piece, own: set[tuple[str, float, float]]
) -> bool:
    """Whether a page's characters show other text between the two, in their column. own: spot() of the two tags' own characters."""
    if label.box is None or title.box is None:
        return False
    left, right = min(label.box[0], title.box[0]), max(label.box[2], title.box[2])
    top, bottom = (label.box[1] + label.box[3]) / 2, title.box[1]
    return any(
        c['text'].strip()
        and c.get('tag') != 'Artifact'
        and spot(c) not in own
        and top < (c['top'] + c['bottom']) / 2 < bottom
        and c['x1'] > left
        and c['x0'] < right
        for c in chars
    )


# ------------------------------------------------------------------ the log
def log_refused(log: dict[str, Any], pair: Pair, source: str, why: str) -> None:
    """A pair that stays as it was. `kept_apart`: a person's choice; `refused`: the pairs that a check left alone, each with the reason."""
    row = {'page': pair.page, 'text': pair.label.text, 'into': pair.title.text, 'source': source}
    found = log.setdefault(LOG, {})
    if why == KEPT:
        found.setdefault('kept_apart', []).append(row)
    else:
        found.setdefault('refused', []).append({**row, 'why': why})


def reads(pair: Pair) -> str:
    """The words of the heading once the label is its start."""
    return f'{pair.label.text} {pair.title.text}'


def joined_row(pair: Pair, source: str) -> dict[str, Any]:
    """The pair in the log's `joined`, beside the joins that the work order asked for."""
    return {
        'page': pair.page,
        'text': pair.label.text,
        'into': pair.title.text,
        'reads': reads(pair),
        'auto': True,
        'source': source,
    }


# ------------------------------------------------------------------ a person's choice
def faulty(it: Any) -> str:
    if not isinstance(it, dict):
        return 'an entry that is not a label of a page'
    if type(it.get('page')) is not int or it['page'] < 1:
        return 'an entry without the page of its label'
    if not isinstance(it.get('text'), str) or not it['text'].strip():
        return 'an entry without the words of its label'
    if not isinstance(it.get('into', ''), str):
        return 'an entry whose heading is no text'
    return ''


def _entries(order: Any) -> list[dict[str, Any]]:
    value = order.get(KEY) if isinstance(order, dict) else None
    return [it for it in value if not faulty(it)] if isinstance(value, list) else []


def kept_apart(order: Any) -> dict[tuple[int, str], str]:
    """{(page, the label's letters): the title it is kept separate from}, '' for an entry that names none."""
    return {(it['page'], bare(it['text'])): ' '.join((it.get('into') or '').split()) for it in _entries(order)}


def same_title(named: Any, now: Any) -> bool:
    """Whether a choice that names one title is for the title that is there now. An entry that names none is for whatever title its label has."""
    return not bare(named) or bare(named) == bare(now)


def other_title(order: Any, page: int, label: str, title: str) -> str:
    """The title that a choice for this label was made for when it is another than this one, else ''. Such a choice keeps nothing separate here."""
    named = kept_apart(order).get((page, bare(label)), '')
    return '' if same_title(named, title) else named


def name_of(row: dict[str, Any]) -> str:
    return f'lj:{row["page"]}:{hashlib.sha256(bare(row["text"]).encode()).hexdigest()[:8]}'


def shown(log: Any, source: str | None = None) -> dict[str, list[dict[str, Any]]]:
    """The pairs of one apply.py log, {'joined': […], 'kept_apart': […]}. source: only those whose label's tag comes from there."""
    log = log if isinstance(log, dict) else {}
    found = log.get(LOG) if isinstance(log.get(LOG), dict) else {}
    rows = {
        'joined': [row for row in log.get('joined') or [] if isinstance(row, dict) and row.get('auto')],
        'kept_apart': [row for row in found.get('kept_apart') or [] if isinstance(row, dict)],
    }
    keys = ('page', 'text', 'into', 'reads', 'source')
    return {
        what: [
            {k: row[k] for k in keys if row.get(k) is not None}
            for row in kept
            if not faulty(row) and source in (None, row.get('source'))
        ]
        for what, kept in rows.items()
    }


def late(record: Any) -> dict[str, list[dict[str, Any]]]:
    """The pairs of a finished run (its record.json) that the review's own check can't show, since it stops before hidden lines are given back: labels given
    back and joined, and those kept apart in that run, which would be joined without the choice."""
    record = record if isinstance(record, dict) else {}
    given_back = (record.get('apply') or {}).get(RESTORE_LOG) or []
    rows = [
        {
            **{k: row.get(k) for k in ('page', 'text')},
            'into': row['heading_join'].get('reads', '')[len(row['text']) :].strip(),
            'reads': row['heading_join'].get('reads', ''),
            'source': RESTORED,
        }
        for row in given_back
        if isinstance(row, dict) and row.get('done') and isinstance(row.get('heading_join'), dict) and not faulty(row)
    ]
    kept = [{k: it[k] for k in ('page', 'text', 'into') if it.get(k)} for it in _entries(record.get('workorder'))]
    return {'joined': rows + kept}


def offers(found: Any, wo: Any = None, late: Any = None) -> list[dict[str, Any]]:
    """The pairs a person can decide about, in page order. found: shown() of the review's own check. late: late() of the result that the review looks at.
    wo: the order the review starts from, whose entries stay listed so that they can be taken back. An entry for another title than the label has now
    changes nothing about the pair: 'was_for' names that title."""
    out: dict[str, dict[str, Any]] = {}
    for part in (found, late):
        for what, status in (('joined', 'automatic'), ('kept_apart', SEPARATE)):
            for row in (part or {}).get(what) or [] if isinstance(part, dict) else []:
                if not faulty(row):
                    out.setdefault(name_of(row), {**row, 'id': name_of(row), 'status': status})
    for it in _entries(wo):
        row = out.setdefault(
            name_of(it), {k: it[k] for k in ('page', 'text', 'into') if it.get(k)} | {'id': name_of(it)}
        )
        row['into'] = row.get('into') or it.get('into') or ''
        if not same_title(it.get('into'), row['into']):
            row['was_for'] = it['into']
            continue
        row['status'] = SEPARATE
        row['earlier'] = {'choice': SEPARATE, **{k: it.get(k) for k in ('by', 'on')}}
    return sorted(out.values(), key=lambda row: (row['page'], row['text']))


def addable(
    offered: Iterable[dict[str, Any]], labels: dict[Any, str] | None = None, ai: Any = None
) -> list[dict[str, Any]]:
    """The offers as items of the review page. labels: {page: its printed number}. ai: the order that a review's choices are added to. A pair that it keeps
    apart (the choice came with a PDF edited by hand) stays apart without a choice on the page: 'stands'."""
    labels = labels or {}
    offered = list(offered)
    now = {row['id']: row.get('into') for row in offered}
    stands = {name_of(it) for it in _entries(ai) if same_title(it.get('into'), now.get(name_of(it)))}
    return [
        {
            'id': f'add:{KIND}:{row["id"]}',
            'kind': KIND,
            'key': KIND,
            'target': row['id'],
            'label': f'Chapter label on PDF {row["page"]}',
            'page': row['page'],
            'page_label': labels.get(str(row['page'])) or labels.get(row['page']),
            'before': SEPARATE if row['status'] == SEPARATE else JOIN,
            'default': None,
            'edit': KIND,
            'options': [JOIN, SEPARATE],
            'context': {'status': row['status'], 'note': said(row)},
            'images': [],
            'offer': {k: v for k, v in row.items() if k != 'earlier'},
            **({'earlier': row['earlier']} if row.get('earlier') else {}),
            **({'stands': True} if row['id'] in stands else {}),
        }
        for row in offered
    ]


def said(row: dict[str, Any]) -> str:
    """What the review page says of a pair."""
    title = f'“{row["into"]}”' if row.get('into') else 'its title'
    if row['status'] == SEPARATE:
        heading = f'the heading {title}' if row.get('into') else title
        return f'Kept separate: “{row["text"]}” is read as its own paragraph above {heading}.'
    history = (
        f' An earlier choice kept this label separate from another title, “{row["was_for"]}”. It no longer applies.'
        if row.get('was_for')
        else ''
    )
    return f'Joined automatically: screen readers read “{row["text"]}” and {title} as one heading.{history}'


def _day(value: Any) -> str:
    try:
        day = datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return datetime.date.today().isoformat()
    # the reader's day may be ahead of this computer's
    return value if day <= datetime.date.today() + datetime.timedelta(1) else datetime.date.today().isoformat()


def without(wo: dict[str, Any], page: int, text: str) -> None:
    """Takes a person's choice for one label out of the work order."""
    key = (page, bare(text))
    left = [it for it in wo.get(KEY) or [] if faulty(it) or (it['page'], bare(it['text'])) != key]
    if left:
        wo[KEY] = left
    else:
        wo.pop(KEY, None)


def add(
    wo: dict[str, Any], t: dict[str, Any], v: Any, reviewer: str = '', tag: dict[str, Any] | None = None
) -> str | None:
    """t: the item of addable(). v: {'choice': 'separate' or 'join', 'by', 'on'}, as it was pressed, or the choice alone."""
    v = v if isinstance(v, dict) else {'choice': v}
    offer, choice = t['offer'], v.get('choice')
    if choice not in (JOIN, SEPARATE):
        return 'not a choice for a chapter label'
    before = next(
        (it for it in _entries(wo) if name_of(it) == t['target'] and same_title(it.get('into'), offer.get('into'))),
        None,
    )
    without(wo, offer['page'], offer['text'])
    if choice == JOIN:
        return None
    given = v if v.get('by') else before or t.get('earlier') or {}
    wo.setdefault(KEY, []).append(
        {
            **{k: offer.get(k) or '' for k in ('page', 'text', 'into')},
            'by': str(given.get('by') or reviewer or '').strip(),
            'on': _day(given.get('on')),
            **(tag or {}),
        }
    )
    return None


def check_orders(
    wo: dict[str, Any], adds: Iterable[dict[str, Any]] | None, drop: Callable[[str, Any, str], None]
) -> None:
    """The entries that stay are exactly those that a person chose for a label this review shows."""
    if KEY not in wo:
        return
    offered = {t['target']: t['offer'] for t in adds or []}
    good, seen = [], set()
    for it in wo[KEY] if isinstance(wo[KEY], list) else [wo[KEY]]:
        why = faulty(it)
        if not why:
            offer = offered.get(name_of(it))
            if offer is None or not same_title(it.get('into'), offer.get('into')):
                why = UNKNOWN
            elif name_of(it) in seen:
                why = 'the same one twice'
            elif not str(it.get('by') or '').strip():
                why = NOBODY
        if why:
            drop(KEY, it, why)
            continue
        seen.add(name_of(it))
        good.append(it)
    if good:
        wo[KEY] = good
    else:
        del wo[KEY]


def keep_good(wo: dict[str, Any], last: int, drop: Callable[[str, Any, str], None]) -> list[dict[str, Any]]:
    """Leaves only the entries that name a label on a page of this PDF, and returns them: the part of the check that needs no offers. last: its last page."""
    good = []
    for it in wo[KEY] if isinstance(wo[KEY], list) else [wo[KEY]]:
        if why := faulty(it) or ('' if it['page'] <= last else 'its page is not in this PDF'):
            drop(KEY, it, why)
        else:
            good.append(it)
    wo[KEY] = good
    return good


Place = tuple[int, str, str]  # (page, a label, the words directly below it) in lib/labelplaces.py's reading of a PDF


def carry(
    entries: Any,
    shift: Callable[[int], tuple[int | None, Any, str]],
    now: Sequence[Place] | None,
    before: Sequence[Place] | None = None,
) -> tuple[list[dict], list[tuple[str, Any]]]:
    """The entries for a PDF edited by hand: those whose label still stands above the same title there. shift(page): (the page there, how it was found, why
    it is not). now: the labels of the edited PDF, None when it can't be read. before: those of the PDF that the entries were made for, as far as they stood
    apart in it; the entries themselves when it is not given. Returns (the entries, [(why not, an entry)])."""

    def pair(label: Any, title: Any) -> tuple[str, str]:
        return bare(label), bare(title)

    good = [it for it in entries if not faulty(it)] if isinstance(entries, list) else []
    was = (
        collections.Counter(pair(it['text'], it.get('into')) for it in good)
        if before is None
        else collections.Counter(pair(label, title) for _page, label, title in before)
    )
    there = collections.Counter(pair(label, title) for _page, label, title in now or [])
    out, lost = [], []
    for it in entries if isinstance(entries, list) else []:
        why = faulty(it)
        page, _how, gone = (None, None, why) if why else shift(it['page'])
        if page is not None:
            gone = _not_the_same(it, page, now, was[pair(it['text'], it.get('into'))], there)
        if gone:
            lost.append((gone, it))
        else:
            out.append({**it, 'page': page})
    return out, lost


def _not_the_same(
    it: dict[str, Any], page: int, now: Sequence[Place] | None, was: int, there: collections.Counter
) -> str:
    """Why an entry can't be kept for a page of an edited PDF, or ''. was, there: how often the PDFs have its label above its title. That a page is the one it
    was proves nothing about the words on it."""
    if now is None:
        return UNREADABLE
    label, title = bare(it['text']), bare(it.get('into'))
    titles = [words for at, text, words in now if at == page and bare(text) == label]
    if not titles:
        return NOT_THERE
    same = [words for words in titles if title and bare(words) == title]
    if not same:
        return f'{OTHER_TITLE}: “{titles[0]}”'
    return '' if len(same) == 1 and there[label, title] == max(was, 1) else SEVERAL


def short(it: Any) -> Any:
    return {k: it.get(k) for k in ('page', 'text')} if isinstance(it, dict) else it
