"""tablespan.py: a printed table on a scan that goes on over the next pages, offered and built as one (#227; checklist 5.9, WCAG 1.3.1).

lib/tablereview.py lists every table that may go on over another page, because half a table must never be built. Here such pages are read page by
page and put together when the pages themselves say that they hold one table, and only then:

    the same columns in the same places, and the same column names: letter for letter, with their case, units, signs and points
    over the later part the same table number, or the word "continued"; and no other title
    nothing between the parts, on the page or in the tags, but notes, page numbers, running heads and the title said again
    a printed line under the last row, and every check of a single table on every part

    add_offers(out, book)                    adds the joined tables to tablereview.offers()'s answer and takes their pages off the manual list
    whole(offer)                             whether the parts of a saved offer still make up the table, each with its rows and its picture
    runs(offer)                              every marked run it takes, its page with it
    between(offer)                           the runs of the notes, page numbers and running heads between its parts, which are read after it
    build(pdf, offer, header_rows, …)        tags one Table over all pages. Refused comes before the first change; any other error may come after it

One offer holds the rows of all parts, the column names once. What a later page prints again (column names, "Table 3 (continued)") is named in the
offer's parts, loses its tag in build(), and is marked as decoration by the executor. Everything in doubt stays on the manual list.
"""

import math
import os
import re
from dataclasses import dataclass, field
from typing import Any

import pikepdf

from lib import scantables, tablechecks, tablereview, tagfix

Run = tuple[int, int, int]  # page, form (0: the page itself), MCID
EMPTY, OBJECT = 'empty', 'object'  # what else a tag can hold: _Tree.read()

MOST = 5  # pages of one table
NOTES_MOST = 12  # printed lines under a part that are taken for its notes
EDGE = 0.13  # the running heads and page numbers stand in this share of the page, at the top and at the bottom
NOTE_SIGN = re.compile(
    r'\W{0,3}(?:[Ss]ources?|[Nn]otes?|SOURCES?|NOTES?|Based on|Adapted from)\b|[*†‡§¶]|\(?[a-z\d]{1,2}[.)]?\s+["“(]?[A-Z]'
)
_MARK = r"(?:continued|continuation|cont[’'.]?d\.?|cont\.)"
_IN_BRACKETS = rf'(?:\(\s*{_MARK}\s*\)|\[\s*{_MARK}\s*\])'
ONLY_MARK = re.compile(rf'(?:{_IN_BRACKETS}|{_MARK})[.:]?', re.I)
MARK_AFTER_LABEL = re.compile(rf'(?:[.,:;–—-]?\s*{_IN_BRACKETS}|[.,:;–—-]?\s*{_MARK}(?=[.,:;]?$))', re.I)
MARK_AT_END = re.compile(rf'(?:\s*{_IN_BRACKETS}|\s*[.,:;–—-]\s*{_MARK})[.:]?$', re.I)
LABEL = re.compile(r'(table|tab\.|appendix table)\s*([0-9]+(?:[.\-–][0-9]+)*[a-z]?|[ivxl]+)(?![\w])', re.I)
GOES_ON = re.compile(
    r'[\s(\[.,:;–—-]*(?:table\s+(?P<number>[\w.\-–]*\w)[\s(\[.,:;–—-]*)?(?:contin(?:ued|ues)|cont[’\'.]?d?)\b'
    r'(?:\s+on\s+(?:the\s+)?(?:next|following)\s+page)?[\s)\].,:;–—-]*',
    re.I,
)
PAGE_NUMBER = re.compile(r'\W*(?:\d{1,4}|[ivxlc]{1,7})\W*', re.I)
SHA = re.compile(r'[0-9a-f]{64}')
CROP = re.compile(r'figures/[\w\-]+\.png')
_HEADINGS = {'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6'}
STAYS_IN = {'P', 'Span'}  # the only tags in which a note, page number or running head may stand between two parts
REPEATS_IN = STAYS_IN | _HEADINGS | {'L', 'LI', 'LBody', 'Lbl'}  # and what is printed again, which loses its tags
SPEAKS = ('/ActualText', '/Alt', '/E')
plain = lambda text: ' '.join((text or '').split())  # only the spaces and line breaks don't count


class _No(Exception):
    """These pages aren't offered as one table: the reason."""


@dataclass
class Book:
    """What tablereview.offers() has read by the time the single tables are done."""

    pages: list[Any]  # the open pages (lib/plpages.py)
    doc: Any  # the same file in PDFium, for the pictures
    tags: Any  # the same file in pikepdf
    entries: dict[int, list[dict[str, Any]]]  # {page: the digest's scan_tables on it}
    found: dict[int, tuple]  # {page: (its open page, its words, its regions)}
    hidden: tuple  # scantables.hidden_headings()
    side: dict[int, str]  # the pages whose print may not run upright
    before: set[str]  # the offers a person approved in this run
    source: str
    out_dir: str


@dataclass
class _Part:
    page: int
    place: int  # which table of its page
    pg: Any
    words: list[Any]
    region: dict[str, Any]
    offer: dict[str, Any] = field(default_factory=dict)  # as if it were a table of its own
    again: list[Any] = field(default_factory=list)  # the words of its title or its "(continued)" line
    between: list[Any] = field(
        default_factory=list
    )  # the words of notes, page numbers and running heads between it and the next or last part
    told: bool = False  # its title says that it is the same table
    noted: bool = False  # notes stand under it


# ---- which pages may hold one table
def _linked(book: Book, page: int) -> bool:
    """Whether the first table of the next page may go on from the last one of this page."""
    after = book.entries.get(page + 1) or [{}]
    return (after[0].get('continues') or {}).get('page') == page or (page, page + 1) in book.hidden[1]


def _chains(book: Book) -> list[list[int]]:
    """The pages that are tied together, one list for each table: a page with several tables ends one table and may begin the next."""
    out: list[list[int]] = []
    for page in sorted(book.entries):
        if not _linked(book, page):
            continue
        if out and out[-1][-1] == page and len(book.entries[page]) == 1:
            out[-1].append(page + 1)
        else:
            out.append([page, page + 1])
    return out


# ---- what stands between two parts
def _printed(part: _Part) -> list[dict[str, Any]]:
    return scantables.lines_of(part.words)[0]


def _repeated(book: Book, page: int, place: int, text: str) -> bool:
    """Whether the first (place 0) or last (place -1) printed line of a page near it says the same, its numbers left out: a running head."""
    plain = re.sub(r'[\W\d_]+', '', text).casefold()
    if len(plain) < 4:
        return False
    for other in (page - 2, page - 1, page + 1, page + 2):
        if 1 <= other <= len(book.pages):
            pg = book.pages[other - 1]
            lines = scantables.lines_of(scantables.page_words(pg.chars, pg.vis))[0]
            if lines and re.sub(r'[\W\d_]+', '', scantables.text_of(lines[place])).casefold() == plain:
                return True
    return False


def _end_numbers(text: str) -> set[int]:
    """The numbers a line begins or ends with: where a running head has its page number."""
    found = re.match(r'\W*(\d{1,4})\b', text), re.search(r'\b(\d{1,4})\W*$', text)
    return {int(m.group(1)) for m in found if m}


def _counted(book: Book, page: int, text: str) -> bool:
    """Whether a line has the number of its page: the outermost lines of a page near it count on from it."""
    numbers = _end_numbers(text)
    for other in (page - 2, page - 1, page + 1, page + 2):
        if numbers and 1 <= other <= len(book.pages):
            pg = book.pages[other - 1]
            lines = scantables.lines_of(scantables.page_words(pg.chars, pg.vis, hidden=True))[0]
            near = {n for q in lines[:1] + lines[-1:] for n in _end_numbers(scantables.text_of(q))}
            if near & {n + other - page for n in numbers}:
                return True
    return False


def _is_furniture(book: Book, part: _Part, line: dict[str, Any], place: int) -> bool:
    """A running head or a page number: the outermost line of the page, and a number alone, the same on a page near it, or with the page's own number."""
    top, high = part.pg.vis[1], part.pg.vis[3] - part.pg.vis[1]
    at = (line['m'] - top) / high
    if not (at < EDGE if place == 0 else at > 1 - EDGE):
        return False
    text = scantables.text_of(line)
    return (
        bool(PAGE_NUMBER.fullmatch(text)) or _repeated(book, part.page, place, text) or _counted(book, part.page, text)
    )


def _label(title: str) -> tuple[str, str]:
    """("table", "3.2") of "Table 3.2 Wells", or ('', '')."""
    m = LABEL.match(title)
    return (plain(m.group(1)).casefold(), m.group(2)) if m else ('', '')


def _same_title(title: str, first: str) -> bool:
    """Whether a title over a later part says no more than the first part's: its number, its whole title, or only that the table goes on. A part of
    the title, or another word, sign or case in it, may name another table."""
    title, first = plain(title), plain(first)
    if ONLY_MARK.fullmatch(title):
        return True
    m = LABEL.match(title)
    if not m or _label(title) != _label(first):
        return False
    rest = title[m.end() :]
    if again := MARK_AFTER_LABEL.match(rest):
        rest = rest[: 1 if rest[0] in '.:' else 0] + rest[again.end() :]
    else:
        rest = MARK_AT_END.sub('', rest)
    return not rest.strip(' .,:;') or rest == first[LABEL.match(first).end() :]


def _title_of(book: Book, part: _Part) -> str:
    """The title of a part: the one it shows, or the one the file hides."""
    return part.region['caption'] or book.hidden[0][part.page][part.place].get('title') or ''


def _title_again(book: Book, part: _Part, first: _Part, lines: list[dict[str, Any]]) -> None:
    """The lines over a later part say the first part's title again, or only its number, or that the table goes on. So does a hidden title."""
    title = _title_of(book, first)
    said = ' '.join(scantables.text_of(q) for q in lines)
    hidden = book.hidden[0][part.page][part.place].get('title') or ''
    for text, why in (
        (said, 'other words stand over the part on the later page'),
        (hidden, 'the pages name two tables'),
    ):
        if text and not _same_title(text, title):
            raise _No(why)
    part.told = bool(said or hidden)
    part.again += [w for q in lines for w in q['w']]


def _check_over(book: Book, part: _Part, first: _Part) -> None:
    lines = [q for q in _printed(part) if q['m'] < part.offer['lines'][0][0]]
    if lines and _is_furniture(book, part, lines[0], 0):
        part.between += lines[0]['w']
        lines = lines[1:]
    _title_again(book, part, first, lines)


def _check_under(book: Book, part: _Part, first: _Part) -> None:
    """Under a part that goes on stand only notes, a page number or running foot, and a line saying that it goes on."""
    height = part.region['H']
    lines = [q for q in _printed(part) if q['m'] > part.offer['lines'][-1][1]]
    if lines and _is_furniture(book, part, lines[-1], -1):
        part.between += lines[-1]['w']
        lines = lines[:-1]
    number = _label(plain(_title_of(book, first)))[1]
    ends = [q for q in lines if (m := GOES_ON.fullmatch(scantables.text_of(q))) and m['number'] in (None, number)]
    part.again += [w for q in ends for w in q['w']]
    lines = [q for q in lines if q not in ends]
    last = None
    for q in lines:
        apart = last is None or q['m'] - last > 1.9 * height
        if apart and not NOTE_SIGN.match(scantables.text_of(q)):
            raise _No('other text stands under the part on the earlier page')
        last = q['m']
    if len(lines) > NOTES_MOST:
        raise _No('other text stands under the part on the earlier page')
    part.noted = bool(lines)
    part.between += [w for q in lines for w in q['w']]


# ---- whether two parts are one table
def _names(rows: list[list[dict[str, Any]]]) -> list[list[tuple]]:
    """Column names as they are compared: each cell's place and reach, and its words with their case, units, signs and points."""
    return [[(c['col'], c['colspan'], c['rowspan'], plain(c['text'])) for c in row] for row in rows]


def _head(part: _Part) -> list[list[tuple]]:
    return _names(part.offer['rows'][: part.offer['header_rows']])


def _row_goes_on(part: _Part, before: _Part) -> bool:
    """The first row of a later part may be the rest of the last row before it: it has no name, or its text begins in the middle of a sentence."""
    count = part.offer['header_rows']
    row, last = part.offer['rows'][count], before.offer['rows'][-1]
    if not row[0]['text'].strip() and part.offer['header_cols']:
        return True
    body = part.offer['rows'][count + 1 :] + before.offer['rows'][before.offer['header_rows'] :]
    for cell in row:
        small = cell['text'][:1].islower()
        others = [c['text'] for r in body for c in r if c['col'] == cell['col'] and c['text'][:1].isalpha()]
        if small and sum(t[0].islower() for t in others) < 0.5 * max(len(others), 1):
            return True
    return any(re.search(r'[a-z]-$|[a-z],$|\b(?:and|of|the|in|or|for|to)$', c['text'].strip()) for c in last)


def _same_table(book: Book, before: _Part, part: _Part, first: _Part) -> None:
    """Raises _No unless a part is the same table as the one before it."""
    if not scantables._columns_match(before.region, part.region):
        raise _No('the columns stand in other places')
    if before.offer['header_cols'] != part.offer['header_cols'] or _head(before) != _head(part):
        raise _No('the column names are not the same on every page')
    if not _label(plain(_title_of(book, first)))[1]:
        raise _No('no title with a number was read on its first page')
    if not part.told:
        raise _No('nothing over the later page says that it is the same table')
    if _row_goes_on(part, before):
        raise _No('a row may go on over the page')


def _read_part(book: Book, part: _Part, last: bool, name: str) -> None:
    """Reads one part as a table of its own, with every check of one, and makes its picture. Only the last part needs a closing line."""
    if part.page in book.side:
        raise _No(book.side[part.page])
    beside = book.hidden[0][part.page][part.place]
    if beside.get('names'):
        raise _No(tablechecks.HIDDEN_NAMES)
    if part.region['kind'] != 'table':
        raise _No('too little to tell its rows and columns')
    page = book.doc[part.page - 1]
    image = page.render(scale=tablereview.DPI / 72).to_pil().convert('L')
    try:
        got = tablereview.read(
            part.region, part.words, tablereview._rules_around(image, part.pg, part.region, 5), part.pg.height
        )
    except tablereview._Not as why:
        raise _No(str(why)) from None
    path = os.path.join(book.out_dir, name)
    box = tablereview._picture(page, part.pg, part.region['bbox'], path)
    caption = book.entries[part.page][part.place].get('caption')
    offer = tablereview._offer(book.source, part.page, 1, part.region, got, caption, (path, name), box)
    closed = got['end'] if last else got['end'] or part.region['bbox'][3]
    part.offer, why = tablereview._once_more(offer, closed, part.region, part.words, image, part.pg, set())
    if why:
        raise _No(why)


def _shift(note: str, by: int) -> str:
    """A note on a part, with the row numbers of the whole table."""
    return re.sub(r'\b(row )(\d+)', lambda m: f'{m.group(1)}{int(m.group(2)) + by}', note)


def _runs_of(part: _Part, words: list[Any], why: str) -> list[list[int]]:
    """The marked runs of these words. No other word of the page may share one of them: why says what that means."""
    mine = {id(w) for w in words}
    runs = {run for w in words for run in w[5]}
    if any(run in runs for w in part.words if id(w) not in mine for run in w[5]) or any(not w[5] for w in words):
        raise _No(why)
    return [list(run) for run in sorted(runs)]


def _join(parts: list[_Part], offer_id: str) -> dict[str, Any]:
    """One offer over all parts. The top-level picture, box and columns are the first part's."""
    first = parts[0].offer
    count = first['header_rows']
    rows, lines, about, cautions, notes, under = [], [], [], [], [], []
    for part in parts:
        o = part.offer
        skip = count if part is not parts[0] else 0
        start, by = len(rows), len(rows) - skip
        rows += o['rows'][skip:]
        lines += o['lines'][skip:]
        about.append(
            {
                **{key: o[key] for key in ('page', 'bbox', 'crop', 'crop_sha256', 'crop_box')},
                'rows': [start, len(rows)],
                'repeated_header_rows': skip,
                'continued_line': scantables.text_of({'w': part.again}) or None,
                'header': o['rows'][:skip],
                'again': _runs_of(part, part.again, 'the words of its title can not be told from the text beside them'),
                'between': _runs_of(
                    part, part.between, 'the notes between its parts can not be told from the text beside them'
                ),
            }
        )
        cautions += [
            f'PDF {part.page}: {_shift(t, by)}'
            for t in o['uncertain']
            if not (skip and t == 'No printed table title was found.')
        ]
        notes += [_shift(t, by) for t in o.get('notes') or []]
        if part.noted and part is not parts[-1]:
            under.append(part.page)
    if under:
        where = ' and '.join(f'PDF {page}' for page in under)
        notes.append(f'The notes under the table on {where} are read after the whole table.')
    return {
        **{key: value for key, value in first.items() if key != 'notes'},
        'id': offer_id,
        'lines': lines,
        'rows': rows,
        'uncertain': cautions,
        'pages': [part.page for part in parts],
        'parts': about,
        **({'notes': notes} if notes else {}),
    }


def _table_of(book: Book, pages: list[int], number: int, made: list[str]) -> dict[str, Any]:
    """The offer of the table on these pages. Raises _No with the reason why they aren't offered as one. made: the pictures written so far."""
    if len(pages) > MOST:
        raise _No(f'it goes on over more than {MOST} pages')
    if any(page not in book.found or len(book.found[page][2]) != len(book.entries[page]) for page in pages):
        raise _No('a part of it could not be read')
    parts = []
    for page in pages:
        pg, words, regions = book.found[page]
        place = len(regions) - 1 if page == pages[0] else 0
        parts.append(_Part(page, place, pg, words, regions[place]))
    first = parts[0]
    if first.region['continued'] and scantables.CONT.search(first.region['caption'] or ''):
        raise _No('its first part says that it goes on from an earlier page')
    for part in parts:
        name = f'figures/table_p{pages[0]:03d}_{number}' + (f'_p{part.page:03d}' if part is not first else '') + '.png'
        made.append(name)
        _read_part(book, part, part is parts[-1], name)
    for before, part in zip(parts, parts[1:]):
        _check_under(book, before, first)
        _check_over(book, part, first)
        _same_table(book, before, part, first)
    offer = _join(parts, f't-{pages[0]}-{number}')
    if not whole(offer):
        raise _No('a part of it could not be read')
    if why := tablereview.check(offer, offer['header_rows'], offer['header_cols']):
        raise _No(why.rstrip('.'))
    try:
        build(book.tags, offer, offer['header_rows'], offer['header_cols'], only_check=True)
    except tablereview.Refused as why:
        raise _No(str(why).rstrip('.')) from None
    return offer


def add_offers(out: dict[str, Any], book: Book) -> None:
    """Puts each table over several pages that can be offered into out['offers'], in the order of the pages, and takes its parts out of
    out['not_offered']. The others stay there as they are; out['not_joined'] says why, for each."""
    left = []
    for pages in _chains(book):
        made: list[str] = []
        try:
            if any(tuple(o['bbox']) in _boxes(book, pages) for o in out['offers'] if o['page'] in pages):
                raise _No('a part of it was approved as a table of its own')
            number = len(book.entries[pages[0]])  # it is the last table of its page: no other one has this number
            offer = _table_of(book, pages, number, made)
        except _No as why:
            left.append({'pages': pages, 'why': str(why)})
            for name in made:
                if os.path.isfile(path := os.path.join(book.out_dir, name)):
                    os.remove(path)
            continue
        out['offers'].append(offer)
        for page in pages:  # its entry is the last one of the first page, and the first one of the others
            rows = [k for k, row in enumerate(out['not_offered']) if row['page'] == page]
            del out['not_offered'][rows[-1 if page == pages[0] else 0]]
    out['offers'].sort(key=lambda o: o['page'])
    if left:
        out['not_joined'] = left


def _boxes(book: Book, pages: list[int]) -> set[tuple]:
    regions = [(page, book.found[page][2]) for page in pages if page in book.found and book.found[page][2]]
    return {tuple(r[-1 if page == pages[0] else 0]['bbox']) for page, r in regions}


# ---- a saved offer
def runs(offer: dict[str, Any]) -> set[Run]:
    """Every marked run an offer takes: its cells, and what its later pages print again."""
    out = {
        (page, *run)
        for page, row in zip(tablereview.row_pages(offer), offer['rows'])
        for cell in row
        for run in map(tuple, cell['runs'])
    }
    return out | set(again(offer))


def _again(part: dict[str, Any]) -> list[tuple[int, int]]:
    """What a part prints again, as (form, MCID): its column names, then its title."""
    return [tuple(run) for row in part['header'] for cell in row for run in cell['runs']] + [
        tuple(run) for run in part['again']
    ]


def again(offer: dict[str, Any]) -> list[Run]:
    """What the later pages print again, and "continued" under an earlier part: the runs that become decoration."""
    return [(part['page'], *run) for part in offer.get('parts') or [] for run in _again(part)]


def between(offer: dict[str, Any]) -> set[Run]:
    """The runs of the notes, page numbers and running heads between the parts. They keep their tags, and are read after the whole table."""
    return {(part['page'], *run) for part in offer.get('parts') or [] for run in part['between']}


def _is_run(run: Any) -> bool:
    return isinstance(run, list) and len(run) == 2 and all(type(v) is int and v >= 0 for v in run)


def _is_box(box: Any) -> bool:
    """[x0, y0, x1, y1] with a size, in numbers that can be drawn."""
    return (
        isinstance(box, (list, tuple))
        and len(box) == 4
        and all(type(v) in (int, float) and math.isfinite(v) for v in box)
        and box[2] > box[0]
        and box[3] > box[1]
    )


def _is_part(part: dict[str, Any], header: list[list[tuple]]) -> bool:
    """Whether a part has all that is shown and used of it: its page, its rows, its picture with its place on the page, and the same column names."""
    return (
        type(part['page']) is int
        and [type(n) for n in part['rows']] == [int, int]
        and isinstance(part['crop'], str)
        and CROP.fullmatch(part['crop']) is not None
        and isinstance(part['crop_sha256'], str)
        and SHA.fullmatch(part['crop_sha256']) is not None
        and _is_box(part['crop_box'])
        and _is_box(part['bbox'])
        and all(map(_is_run, part['again'] + part['between']))
        and (not part['repeated_header_rows'] or _names(part['header']) == header)
    )


def whole(offer: dict[str, Any]) -> bool:
    """Whether an offer's parts are its pages in order, one after the other, hold each of its rows once, and each have a picture of their own that
    can be shown. True for a table of one page."""
    parts, pages = offer.get('parts'), offer.get('pages')
    if parts is None and pages is None:
        return True
    try:
        at = [part['page'] for part in parts]
        ends = [0, *(part['rows'][1] for part in parts)]
        header = _names(offer['rows'][: offer['header_rows']])
        return (
            all(_is_part(part, header) for part in parts)
            and at == list(pages) == list(range(offer['page'], offer['page'] + len(parts)))
            and 2 <= len(parts) <= MOST
            and [part['rows'][0] for part in parts] == ends[:-1]
            and all(a < b for a, b in zip(ends, ends[1:]))
            and ends[-1] == len(offer['rows'])
            and [part['repeated_header_rows'] for part in parts] == [0] + [offer['header_rows']] * (len(parts) - 1)
            and all(len(part['header']) == part['repeated_header_rows'] for part in parts)
            and len({part['crop'] for part in parts}) == len(parts)
            and all(offer[key] == parts[0][key] for key in ('bbox', 'crop', 'crop_sha256', 'crop_box'))
        )
    except (KeyError, TypeError, IndexError, AttributeError):
        return False


def pictures(offer: dict[str, Any]) -> list[tuple[str, str]]:
    """[(picture, its sha256)] of everything a person sees of an offer."""
    return [(str(x.get('crop') or ''), x.get('crop_sha256')) for x in [offer, *(offer.get('parts') or [])]]


# ---- building an approved table
def _alone(offer: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    """A part as a table of its own, with its own column names."""
    rows = part['header'] + offer['rows'][slice(*part['rows'])]
    return {'page': part['page'], 'cols': offer['cols'], 'rows': rows, 'left_out': []}


def _kids(e: Any) -> list[Any]:
    k = e.get('/K')
    return [] if k is None else list(k) if isinstance(k, pikepdf.Array) else [k]


def _is_element(k: Any) -> bool:
    return isinstance(k, pikepdf.Dictionary) and '/S' in k


class _Tree:
    """The tags as they stand: who owns a run, and what is read between two of them."""

    def __init__(self, pdf: Any, pages: list[int]):
        self.pdf = pdf
        self.root = pdf.Root.StructTreeRoot
        self.slots = tablereview._slots(self.root.ParentTree, {})
        self.page_of = {pdf.pages[p - 1].obj.objgen: p for p in pages}
        self.roles = {str(k): str(v) for k, v in (self.root.get('/RoleMap') or {}).items()}

    def kind(self, e: Any) -> str:
        """What a tag is, a type of the file's own followed to the standard one."""
        name, seen = str(e.get('/S', '/StructTreeRoot')), set()
        while name in self.roles and name not in seen:
            seen.add(name)
            name = self.roles[name]
        return name[1:]

    def holder(self, page: int, form: int) -> Any:
        return self.pdf.get_object((form, 0)) if form else self.pdf.pages[page - 1].obj

    def slot(self, run: Run) -> tuple[Any, int]:
        """(the index array, the place) of a run."""
        key = self.holder(*run[:2]).get('/StructParents')
        at = self.slots.get(int(key)) if key is not None else None
        array = at[0][at[1]] if at else None
        if not isinstance(array, pikepdf.Array) or run[2] >= len(array):
            raise tablereview.Refused('A word of this table is not in the tag tree.')
        return array, run[2]

    def owner(self, run: Run) -> Any:
        array, i = self.slot(run)
        if not isinstance(array[i], pikepdf.Dictionary):
            raise tablereview.Refused('A word of this table is no longer in the tag tree. The table was left as it is.')
        return array[i]

    def chain(self, e: Any) -> list[Any]:
        """e and every tag above it, up to and with the part of the document that holds the paragraphs."""
        out = [e]
        while self.kind(out[-1]) not in tablereview.HOSTS:
            up = out[-1].get('/P')
            if not isinstance(up, pikepdf.Dictionary) or len(out) > 60:
                raise tablereview.Refused('The tags around this table could not be read.')
            out.append(up)
        return out

    def run_of(self, k: Any, at: Any) -> Run | None:
        """A kid that is a marked run -> the run, with page 0 for a page outside the table. at: the page its tag names."""
        if isinstance(k, int):
            return self.page_of.get(at, 0), 0, k
        if isinstance(k, pikepdf.Dictionary) and '/MCID' in k:
            page = k.Pg.objgen if '/Pg' in k else at
            return self.page_of.get(page, 0), k.Stm.objgen[0] if '/Stm' in k else 0, int(k.MCID)
        return None

    def read(self, e: Any, at: Any, above: list[Any], out: list[tuple[Any, list[Any]]]) -> list[tuple[Any, list[Any]]]:
        """Everything under a tag in the order it is read, each with the tags around it: a run, EMPTY for a tag that holds nothing, OBJECT for a link
        area or anything else that is no text."""
        if len(above) > 60:
            raise tablereview.Refused('The tags around this table could not be read.')
        at = e.Pg.objgen if '/Pg' in e else at
        path, kids = [*above, e], _kids(e)
        if not kids:
            out.append((EMPTY, path))
        for k in kids:
            if _is_element(k):
                self.read(k, at, path, out)
            else:
                out.append((self.run_of(k, at) or OBJECT, path))
        return out


def _only(tree: _Tree, path: list[Any], kinds: set[str]) -> bool:
    """Whether tags are all of these kinds, with no spoken text of their own and no name that another tag may point to."""
    return all(tree.kind(e) in kinds and not any(key in e for key in (*SPEAKS, '/ID')) for e in path)


def _check_between(tree: _Tree, order: list[tuple[Any, list[Any]]], mine: set[Run], offer: dict[str, Any]) -> None:
    """Between the first and the last word of the table everything is accounted for: its cells, what a later page prints again, and the notes, page
    numbers and running heads that were found between the parts, in plain paragraphs. Anything else would be read at another place."""
    refuse = tablereview.Refused
    stays, repeated = between(offer), runs(offer) - mine
    for leaf, path in order:
        if leaf is OBJECT:
            raise refuse('A link or another object stands between the words of this table.')
        if leaf in mine:
            if any('/ID' in e for e in path if tree.kind(e) not in tablereview.INLINE):
                raise refuse('Another tag may point to a paragraph of this table.')
        elif leaf not in repeated:  # what is printed again: _check_repeated()
            if leaf is not EMPTY and leaf not in stays:
                raise refuse('Other text is read between the pages of this table.')
            if not _only(tree, path, STAYS_IN):
                raise refuse(
                    'A heading, a link or a text with its own spoken words is read between the pages of this table.'
                )


def _check_repeated(tree: _Tree, offer: dict[str, Any], host: Any) -> None:
    """What a later page prints again can lose its tags without losing anything else."""
    refuse = tablereview.Refused
    for part in offer['parts']:
        for run in ((part['page'], *r) for r in _again(part)):
            chain = tree.chain(tree.owner(run))
            if len(chain) < 2 or chain[-1].objgen != host.objgen:
                raise refuse('The title on a later page belongs to another part of the document.')
            path = chain[:-1]
            if any(key in e for e in path for key in SPEAKS):
                raise refuse('The title or a column name on a later page has its own spoken text, which would be lost.')
            if any(not _is_element(k) and tree.run_of(k, None) is None for e in path for k in _kids(e)):
                raise refuse('The title or a column name on a later page holds a link.')
            if not _only(tree, path, REPEATS_IN):
                raise refuse(
                    'The title or a column name on a later page holds a link or another tag that would be lost.'
                )


def _check_tags(tree: _Tree, offer: dict[str, Any]) -> None:
    """The parts are read one after the other, in one part of the document, with nothing between them that isn't accounted for, and no paragraph holds
    words of two parts. What is printed again can lose its tag."""
    refuse = tablereview.Refused
    part_of = {
        (page, *run): page
        for page, row in zip(tablereview.row_pages(offer), offer['rows'])
        for c in row
        for run in c['runs']
    }
    blocks: dict[tuple, set[int]] = {}
    hosts, tops = {}, {}
    for run, page in part_of.items():
        chain = tree.chain(tree.owner(run))
        if len(chain) < 2:
            raise refuse("Some of this table's words stand outside any paragraph.")
        hosts[chain[-1].objgen] = chain[-1]
        blocks.setdefault(chain[-2].objgen, set()).add(page)
        tops[chain[-2].objgen] = chain[-2]
    if len(hosts) != 1:
        raise refuse('The parts of this table belong to different parts of the document.')
    if any(len(pages) > 1 for pages in blocks.values()):
        raise refuse('One paragraph holds words of this table from two pages.')
    host = next(iter(hosts.values()))
    children = _kids(host)
    places = [i for i, k in enumerate(children) if _is_element(k) and k.objgen in tops]
    if len(places) != len(tops):
        raise refuse('The tags around this table could not be read.')
    order: list[tuple[Any, list[Any]]] = []
    at = host.Pg.objgen if '/Pg' in host else None
    for k in children[places[0] : places[-1] + 1]:
        if not _is_element(k):
            raise refuse("Other content stands between this table's words in the tag tree.")
        tree.read(k, at, [], order)
    mine = [i for i, (leaf, _) in enumerate(order) if leaf in part_of]
    read = [part_of[order[i][0]] for i in mine]
    if read != sorted(read):
        raise refuse('The pages of this table are not read one after the other.')
    _check_between(tree, order[mine[0] : mine[-1] + 1], set(part_of), offer)
    _check_repeated(tree, offer, host)


def _check_streams(tree: _Tree, offer: dict[str, Any]) -> None:
    """What is printed again stands in marked content that can be made decoration."""
    for part in offer['parts']:
        wanted: dict[int, set[int]] = {}
        for form, mcid in _again(part):
            wanted.setdefault(form, set()).add(mcid)
        for form, ids in wanted.items():
            holder = tree.holder(part['page'], form)
            resources = holder.get('/Resources') or tree.pdf.pages[part['page'] - 1].get('/Resources') or {}
            source = holder if form else pikepdf.Page(holder)
            seen = {
                tagfix.bdc_mcid(ins.operands, resources)
                for ins in pikepdf.parse_content_stream(source, 'BDC')
                if len(ins.operands) == 2
            }
            if not ids <= seen:
                raise tablereview.Refused('The column names on a later page could not be found in the page.')


def _take_out(tree: _Tree, run: Run, ids: dict[bytes, Any]) -> None:
    """Takes the tag off one run: out of its tag, and every tag that is empty then out of the one above it."""
    array, i = tree.slot(run)
    chain = tree.chain(array[i])
    at = next((e.Pg.objgen for e in chain if '/Pg' in e), None)
    e = chain[0]
    e.K = pikepdf.Array([k for k in _kids(e) if _is_element(k) or tree.run_of(k, at) != run])
    for e, up in zip(chain, chain[1:]):
        if _kids(e):
            break
        up.K = pikepdf.Array([k for k in _kids(up) if not (_is_element(k) and k.objgen == e.objgen)])
        if '/ID' in e:
            ids.pop(bytes(e.ID), None)
    array[i] = None


def _dress(rows: list[Any], offer: dict[str, Any], plan: dict[str, Any], ids: dict[bytes, Any], stem: str) -> int:
    """What each cell of the whole table says it is: its tag, its reach, and the headers it names. -> how many cells name their headers."""
    cells = {(j, i): e for j, row in enumerate(rows) for i, e in enumerate(row.K)}
    count = 0
    for at, e in cells.items():
        info, cell = plan['cells'][at], offer['rows'][at[0]][at[1]]
        e.S = pikepdf.Name.TH if info['th'] else pikepdf.Name.TD
        about = pikepdf.Dictionary(O=pikepdf.Name.Table)
        if info['th']:
            about.Scope = pikepdf.Name('/' + info['scope'])
        if cell['colspan'] > 1:
            about.ColSpan = cell['colspan']
        if info['headers']:
            for j, i in info['headers']:
                if '/ID' not in cells[j, i]:
                    name = f'{stem}-r{j + 1}c{i + 1}'.encode()
                    while name in ids:
                        name += b'x'
                    cells[j, i].ID = pikepdf.String(name)
                    ids[name] = cells[j, i]
            about.Headers = pikepdf.Array([cells[h].ID for h in info['headers']])
            count += 1
        if len(about) > 1:
            e.A = about
        elif '/A' in e:
            del e.A
    return count


def build(
    pdf: Any, offer: dict[str, Any], header_rows: int, header_cols: int, only_check: bool = False
) -> dict[str, Any] | None:
    """Tags the approved table as one Table that stands where its first part stood. Every check of every part comes first: Refused means nothing was
    changed. After the first change no error is a Refused, so nobody can take a half-built table for one that was
    left alone. -> what tablereview.build() says, with `pages` and `again`: the runs that have no tag now and are still to be marked as decoration."""
    refuse = tablereview.Refused
    if not whole(offer) or offer['pages'][-1] > len(pdf.pages):
        raise refuse('The parts of this table do not fit together.')
    plan = tablereview._plan(offer, header_rows, header_cols)
    if '/StructTreeRoot' not in pdf.Root or '/ParentTree' not in pdf.Root.StructTreeRoot:
        raise refuse('The PDF has no tags to build a table from.')
    alone = [_alone(offer, part) for part in offer['parts']]
    for table in alone:
        tablereview.build(pdf, table['page'], table, header_rows, header_cols, only_check=True)
    tree = _Tree(pdf, offer['pages'])
    _check_tags(tree, offer)
    _check_streams(tree, offer)
    if only_check:
        return None
    # ==== from here on everything is written
    try:
        made = [tablereview.build(pdf, table['page'], table, header_rows, header_cols) for table in alone]
        tables = [pdf.get_object(tuple(map(int, said['obj'].split()))) for said in made]
        first, rows = tables[0], list(tables[0].K)
        root = pdf.Root.StructTreeRoot
        ids = tablereview._ids(root.IDTree, {}) if '/IDTree' in root else {}
        for part, table in zip(offer['parts'][1:], tables[1:]):
            own = list(table.K)
            for row in own[: part['repeated_header_rows']]:
                for cell in row.K:
                    if '/ID' in cell:
                        ids.pop(bytes(cell.ID), None)
            for row in own[part['repeated_header_rows'] :]:
                row.P = first
                rows.append(row)
            host = table.P
            host.K = pikepdf.Array([k for k in _kids(host) if not (_is_element(k) and k.objgen == table.objgen)])
        first.K = pikepdf.Array(rows)
        for part in offer['parts']:
            for row in part['header']:
                for run in (tuple(r) for cell in row for r in cell['runs']):
                    array, i = tree.slot((part['page'], *run))
                    array[i] = None
            for run in part['again']:
                _take_out(tree, (part['page'], *run), ids)
        named = _dress(rows, offer, plan, ids, f'table-{offer["page"]}-{first.objgen[0]}')
        if ids or '/IDTree' in root:
            names = [v for k in sorted(ids) for v in (pikepdf.String(k), ids[k])]
            root.IDTree = pikepdf.Dictionary(Names=pikepdf.Array(names))
        return {
            **made[0],
            'rows': len(rows),
            'cells_to_TH': sum(info['th'] for info in plan['cells'].values()),
            'cells_with_headers': named,
            'moved_runs': len(runs(offer)) - len(again(offer)),
            'pages': list(offer['pages']),
            'again': again(offer),
        }
    except refuse as why:  # some of the tags are written, so this is no refusal
        raise RuntimeError(f'the table could not be finished: {why}') from why
