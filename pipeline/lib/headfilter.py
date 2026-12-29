"""headfilter.py: which lines that look like headings the digest shows when a book has more of them than fit (#227).

Most of the lines in a very long list are captions, running heads, page numbers and pieces of sentences, and they took the places of real
headings. Only the book's own text and layout are read. A line judged unlikely is not lost: it fills a place that stays free, and the digest's
note and fulltext.json say how many were left out and why. A list within its limit never comes here, so its digest stays the same.

    place(chars, others, vis)               where a line stands on its page and how far the text around it is
    unlikely(lines, pages, body, contents)  {obj: reason} for the lines that are most likely no headings (REASONS)
    choose(lines, why, cap)                 the lines to show, in their order
    say(counts)                             {reason: number} in words, for the report
    they(counts)                            the same as a sentence about those lines
"""

import re, collections, unicodedata
from lib import digestcover, scripts

BIG = 1.3  # times the body text: a line this large is a title far more often than a running head
EDGE_TOP, EDGE_BOTTOM = 75, 65  # points from the page's edge where running heads and page numbers stand
SHORT_BOLD = 1.1  # times the body text: a short bold line this large is a title, also in lowercase
COUNT_TOP, COUNT_BOTTOM = 0.16, 0.14  # parts of the page's height where a line that carries the page number may stand
SAME_HEIGHT = 6  # points
REPEATS = 3  # pages a running head, or a page number's count, comes back on
GARBLED_PAGE = 5  # lines without words that make a page a map, a chart or a damaged text layer
LONG = 45  # characters: longer than most headings

REASONS = {
    'outside': ('line outside the visible page', 'lines outside the visible page'),
    'caption': ('caption', 'captions'),
    'contents': ('line of the contents pages', 'lines of the contents pages'),
    'page_number': ('page number', 'page numbers'),
    'no_words': ('line without whole words', 'lines without whole words'),
    'running_head': ('running head', 'running heads'),
    'index': ('index entry', 'index entries'),
    'sentence': ('sentence or part of one', 'sentences or parts of one'),
}

CAPTION = re.compile(
    r'\W*(?:fig(?:ure|s)?|tables?|plates?|maps?|charts?|photos?|photographs?|illus(?:tration)?|graphs?|diagrams?|exhibits?)\b\.?\s*'
    r'(?:(?!(?:1[5-9]|20)\d\d\b)\d|[ivxl]+\b[.:]?|[A-Z]\d|[A-Z][-.]\d)',
    re.I,
)  # not years: Photographs 1890–1920
CONTENTS_TITLE = re.compile(
    r'\W*(?:table of )?contents\W*|(?:list of )?(?:figures|tables|maps|illustrations|plates|abbreviations).{0,30}', re.I
)
CODE = re.compile(
    r'\W*(?:[A-Z][a-z]+ [A-Z][a-z]+\W*)?[A-Z]{1,3}[- ]?\d{3,}\b.*'
)  # a catalogue's own number opens its entry
NUMBER = re.compile(r'\W*(?:\d{1,3}|[ivxlc]{1,7})\W*', re.I)
_UNIT = r'(?<![^\W\d_])(?:mm|cm|km|kg|ha|hr|hrs|min|sec|ft|lb|in|pct|per cent|percent|[A-Za-z])(?![^\W\d_])'
MEASURE = re.compile(rf'[\W\d_]*(?:{_UNIT}[\W\d_]*)*')
MASK = re.compile(r'[\dIVXLCivxlc]+\b')
END_NUMBERS = re.compile(r'^\W*(\d{1,4})\b|\b(\d{1,4})\W*$')  # a number that opens or ends a line
INDEX_ENTRY = re.compile(r'[^\W\d_]{3,}.*,\s*\d{1,3}(?!,\d{3}\b)(?!\d)(?:[-–—]\d{1,3})?(?:\s*[,(].*)?$')
INDEX_PAGES = re.compile(r'[^\W\d_].*(?:,\s*\d{1,3}(?:[-–]\d{1,3})?){2,}[,.]?$')

_ONES = 'one|two|three|four|five|six|seven|eight|nine'
_WORDS = rf'(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s](?:{_ONES}))?|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|{_ONES}'
PART = re.compile(
    rf'\W*(?:(?=\S*[^\w\s])\S{{1,8}}\s+)?(?:chapter|lesson|unit|part|section|book)(?:\s*\d{{1,3}}[a-z]?|\s+(?:[ivxlc]+|{_WORDS}))\b',
    re.I,
)
YEARS = re.compile(r'\W*(?:1\d|20)\d\ds?(?:\s*(?:[-–—]|to)\s*(?:\d\d){1,2}s?)?\W*')
SPACED = re.compile(r'\W*[^\W\d_](?:\s+[^\W\d_]){3,}\W*')
VOWEL = re.compile('[aeiouyæœøıəɔ]')


def _latin(c):
    return c.isascii() or unicodedata.name(c, '').startswith(('LATIN', 'MODIFIER', 'COMBINING'))


def words(text):
    """Latin words of three letters or more with a vowel, and every run of two letters or more of another script. A vowel sign or tone mark
    counts as a letter there: Hindi, Thai and Khmer words are full of them."""
    out = [
        w
        for w in re.findall(r'[^\W\d_]{3,}', text)
        if _latin(w[0]) and VOWEL.search(unicodedata.normalize('NFD', w.lower()))
    ]
    return out + [
        w
        for w in ''.join(c if unicodedata.category(c)[0] in 'LM' and not _latin(c) else ' ' for c in text).split()
        if len(w) > 1
    ]


def spaced(text):
    """A word printed with a space after each letter (P R E F A C E), not a row of labels (A B C D, M F M F) or marks read as letters."""
    t = re.sub(r'\W', '', text)
    n = len(set(t.lower()))
    return (
        bool(SPACED.fullmatch(text))
        and (t.isupper() and n >= 3 or t[1:].islower() and n >= 5)
        and bool(words(t))
        and t.lower() not in 'abcdefghijklmnopqrstuvwxyz'
    )


def wordless(text):
    """Under half of the line's letters and signs belong to words."""
    s = re.sub(r'\s', '', text)
    return bool(s) and not scripts.kind(text) and not spaced(text) and sum(map(len, words(text))) < 0.5 * len(s)


def _large_letter(t, size):
    return len(t) == 1 and size >= BIG and t.isalpha() and t == t.upper()  # an index's A, B, C


def place(chars, others, vis):
    """chars: the line's characters; others: the page's other printed characters; vis: the page's visible box. -> box, and the space to the
    nearest text above, below, left and right (None: nothing there; below zero: they overlap)."""
    x0, x1 = min((c['x0'] for c in chars), default=0), max((c['x1'] for c in chars), default=0)
    top, bottom = min((c['top'] for c in chars), default=0), max((c['bottom'] for c in chars), default=0)
    out = {'box': [x0, top, x1, bottom], 'vis': list(vis), 'above': None, 'below': None, 'left': None, 'right': None}

    def nearest(k, gap):
        out[k] = gap if out[k] is None else min(out[k], gap)

    for c in others:
        if c['x1'] > x0 and c['x0'] < x1:
            if c['top'] + c['bottom'] < top + bottom:
                nearest('above', top - c['bottom'])
            else:
                nearest('below', c['top'] - bottom)
        if c['bottom'] > top + 1 and c['top'] < bottom - 1:
            if c['x0'] < x0:
                nearest('left', x0 - c['x1'])
            if c['x1'] > x1:
                nearest('right', c['x0'] - x1)
    return out


def _text(x):
    return unicodedata.normalize('NFC', x['text']).strip()


def _key(x):
    return MASK.sub('#', _text(x).lower()), round(
        x['box'][1] / 8
    )  # the same words at the same height, whatever their numbers


def _with_page_number(lines):
    """The lines at the top or bottom of the page that carry the page number, whatever their words are (Name of the Author 57): the number
    counts along with the pages, at the same height, on three pages or more."""
    at, rows = collections.defaultdict(list), []
    for x in lines:
        t, p, b, v = _text(x), x['page'] or 1, x['box'], x['vis']
        down, up = b[1] - v[1], v[3] - b[3]
        part = PART.match(t)
        side = 'top' if down < COUNT_TOP * (v[3] - v[1]) else 'bottom' if up < COUNT_BOTTOM * (v[3] - v[1]) else None
        if not side or part and not re.search(r'\w', t[part.end() :]):
            continue
        for n in {int(a or z) for a, z in END_NUMBERS.findall(t)}:
            at[side, p - n].append((down if side == 'top' else up, p))
            rows.append((x['obj'], (side, p - n), down if side == 'top' else up))
    return {o for o, k, y in rows if len({p for y2, p in at[k] if abs(y2 - y) <= SAME_HEIGHT}) >= REPEATS}


def _book(lines):
    """What only the whole list shows: the lines without words on each page, the pages each line comes back on, and the lone numbers that count
    along with the pages (page minus number stays the same)."""
    wordless_on, again, same, count = (
        collections.Counter(),
        collections.defaultdict(set),
        collections.defaultdict(set),
        collections.defaultdict(set),
    )
    for x in lines:
        t, p = _text(x), x['page'] or 1
        wordless_on[p] += wordless(t)
        again[_key(x)].add(p)
        same[t.lower()].add(p)
        n = re.sub(r'\W', '', t)
        if n.isdigit() and NUMBER.fullmatch(t):
            count[p - int(n)].add(p)
        for n in set(re.findall(r'^\W*(\d{1,4})\b|\b(\d{1,4})\W*$', t)):
            count[_key(x), p - int(n[0] or n[1])].add(p)
    return wordless_on, again, same, count, _with_page_number(lines)


def _why(x, book, pages, body, contents):
    wordless_on, again, same, count, with_number = book
    t, p, b, v = _text(x), x['page'] or 1, x['box'], x['vis']
    size = x['size'] / body
    bold = (x['bold'] or 0) >= 0.9
    if b[3] <= v[1] or b[1] >= v[3] or b[2] <= v[0] or b[0] >= v[2]:
        return 'outside'
    part = PART.match(t)
    if part and not re.search(r'\w', t[part.end() :]):
        return None  # "Chapter 3" alone is always shown
    if CAPTION.match(t):
        return 'caption'
    if p in contents and not CONTENTS_TITLE.fullmatch(t):
        return 'contents'
    if scripts.kind(t):
        return None  # Chinese, Japanese and Korean lines are not judged
    edge = b[1] - v[1] < EDGE_TOP or v[3] - b[3] < EDGE_BOTTOM
    number, digits = NUMBER.fullmatch(t), re.sub(r'\W', '', t)
    if number and edge and size < BIG:
        return 'page_number'
    if number and digits.isdigit() and len(count[p - int(digits)]) >= REPEATS:
        return 'page_number'
    years = YEARS.fullmatch(t) and (size >= BIG or bold and size >= 1)
    if wordless(t) and not CODE.fullmatch(t) and not years and not _large_letter(t, size):
        alone = all(x[k] is None or x[k] > 15 for k in ('left', 'right'))
        tight = min(g for g in (x['above'], x['below'], 99) if g is not None) < -1
        if wordless_on[p] >= GARBLED_PAGE or not number and (tight or not alone or MEASURE.fullmatch(t)):
            return 'no_words'
    if edge and len(again[_key(x)]) >= REPEATS:
        numbered = any(
            len(count[_key(x), p - int(n[0] or n[1])]) >= REPEATS
            for n in re.findall(r'^\W*(\d{1,4})\b|\b(\d{1,4})\W*$', t)
        )
        if numbered or size < BIG and not ((part or years) and len(same[t.lower()]) < REPEATS):
            return 'running_head'
    if x['obj'] in with_number and size < BIG:
        return 'running_head'
    if size < BIG and (p > 0.85 * pages and INDEX_ENTRY.search(t) or p > 0.8 * pages and INDEX_PAGES.search(t)):
        return 'index'
    before, after = x['prev'] or ('', ''), x['next'] or ('', '')
    if size < BIG:
        short = bold and size >= SHORT_BOLD and len(t) <= LONG
        if (
            re.match(r'[a-zà-ÿ]', t)
            and not short
            and before[0] == 'P'
            and len(before[1]) > LONG
            and not re.match(r'[a-z][.)] ', t)
        ):
            return 'sentence'
        if (
            len(t) > LONG
            and after[0] == 'P'
            and re.match(r'[a-zà-ÿ]{2}', after[1])
            and not re.match(r'(?:(?:\d{1,2}|[A-Z]|[IVX]{1,5})[.)] ?|\d{1,2}(?:\.\d{1,2})+[.)]? )[A-Z]', t)
        ):
            return 'sentence'
        if len(t) > LONG and t.endswith('.') and not bold:
            return 'sentence'
    if (
        t.endswith('.')
        and len(words(t)) >= 4
        and size < 1.5
        and not bold
        and not t.isupper()
        and before[0] in ('P', 'L')
        and after[0] in ('P', 'L')
    ):
        return 'sentence'
    return None


def unlikely(lines, pages, body, contents):
    """lines: [{obj, page, text (whole), size, bold, prev, next (the tag and first words of its neighbors, or None), and place()'s keys}]."""
    book, contents = _book(lines), set(contents)
    found = ((x['obj'], _why(x, book, pages, body, contents)) for x in lines)
    return {o: w for o, w in found if w}


def choose(lines, why, cap):
    """lines: in page order. Likely headings first; the places they leave free go to the others, the largest and boldest first. With more likely
    headings than places: half of them the largest, half from the whole document (lib/digestcover.py)."""
    if len(lines) <= cap:
        return lines
    likely = [x for x in lines if x['obj'] not in why]
    if len(likely) > cap:
        keep = {x['obj'] for x in sorted(likely, key=lambda x: (-x['size'], x['page'] or 0))[: cap // 2]}
        keep |= {x['obj'] for x in digestcover.cover([x for x in likely if x['obj'] not in keep], cap - cap // 2)}
    else:
        rest = sorted(
            (x for x in lines if x['obj'] in why), key=lambda x: (-x['size'], -(x['bold'] or 0), x['page'] or 0)
        )
        keep = {x['obj'] for x in likely + rest[: cap - len(likely)]}
    return [x for x in lines if x['obj'] in keep]


def say(counts):
    out = [f'{n:,} {REASONS.get(k, (k, k))[n != 1]}' for k, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
    return ', '.join(out[:-1]) + ' and ' + out[-1] if len(out) > 1 else ''.join(out)


SAID = {
    'outside': ('stands outside the visible page', 'stand outside the visible page'),
    'contents': ('belongs to the contents pages', 'belong to the contents pages'),
    'no_words': ('has no whole words', 'have no whole words'),
}  # the others are what they are: 5 are captions


def they(counts):
    """The same as a sentence about the lines: "320 have no whole words, 5 are sentences or parts of one and 1 is a page number"."""

    def one(k, n):
        if k in SAID:
            return f'{n:,} {SAID[k][n != 1]}'
        what = REASONS.get(k, (k, k))[n != 1]
        return f'{n:,} are {what}' if n != 1 else f'1 is {"an" if what[0] in "aeiou" else "a"} {what}'

    out = [one(k, n) for k, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])) if n]
    return ', '.join(out[:-1]) + ' and ' + out[-1] if len(out) > 1 else ''.join(out)
