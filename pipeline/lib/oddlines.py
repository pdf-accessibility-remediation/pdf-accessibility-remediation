"""lib/oddlines.py: the lines a hiding rule hides that look like neither a page number nor a running head (#227). A hiding rule matches
the words of a line, so a table cell "34", a verse number or a picture's label goes with the page numbers when it stands where they do. The
reviewer's list names it, with its page, and a person can let screen readers read it (lib/keeplines.py). No PDF library: apply.py's hidden_lines()
gives plain lines.

    strangers(hidden, others, labels)   the hidden lines that fit neither, each with the reason ('number', 'words' or 'heading')
    stays(line, lines)                  such a line is a chapter's or part's label, which isn't hidden
    named(odd, pg)                      the words of the finding that names them, for the "Deferred" list

A line fits when any of these holds:
  its number   the number at one of its ends belongs to its page: the page's label, or the count that other pages show in the same place;
               or OCR may have read that number so ("l76", "17b", "76" for 176)
  its words    the same words are hidden on another page nearby, in the same place, and the line has no two signs of a title
               (bandlines.signs). A chapter's or part's label needs its own number again ("Chapter 11" is not "Chapter 10" repeated), and
               words that never stand beside a page number don't repeat a head where three other heads have one; or it is the only one
               with its words, has no number, and three known heads have its height, size and capitals, most of them without a number too
A line that fits is named all the same when the publisher tagged it as a heading (its 'heading'), unless two other pages hide a heading with
the same letters: such a book tags its running heads so. A scan's headings are the automatic tagger's guess and aren't asked.
Only what the pages of the book show is compared, so a book whose rules hide very few lines gets more names than others.
"""

import collections, functools, re
from typing import Any
from lib import runheads
from lib.bandlines import CASED, HEIGHT, LARGER, MISREAD, clear, same_letters, signs, usual

EDGE = 100  # pt: a number this near the top or bottom of the page may be its page number
NEAR = 20  # pages: how far away the pages may be that show the count this page's number belongs to
WORDS_NEAR = 60  # pages: how far away the same words may stand (a chapter's head)
LEVEL = 14  # pt: how far apart two lines of the same kind stand at most, measured from the page's edge
SHOWN = 3  # pages that show what is usual
SHORT = 6  # letters and figures: a line with fewer, and fewer than CASED letters, is judged as a number
DIVISION = re.compile(
    r'(?:chapter|part|section|book|lesson|unit|appendix|volume|act|scene)\s*(\S{1,12})', re.I
)  # a label of the text's own divisions, alone on its line
WORDS = 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()
LABEL = re.compile(
    rf'(chapter|part|section|book|lesson|unit|appendix|volume|act|scene)\s+(\d{{1,3}}|[ivxl]{{1,7}}|{"|".join(WORDS)})[.:]?',
    re.I,
)  # with its space and a real number: "Appendix A" is for a person. audit.py and plainheads.py ask how a line begins with it
JOINED = re.compile(
    r'(CHAPTER|PART|SECTION|BOOK|LESSON|APPENDIX|VOLUME|SCENE|Chapter|Part|Section|Book|Lesson|Appendix|Volume|Scene)([IVX]{1,7})[.:]?'
)  # the space
# lost ("PARTI", "ChapterIV"), with the number in capitals, since "Parti" is a word. No act and no unit: "ACTIV", "UNITI". Only for stays()
ROMAN = ((100, 'c'), (90, 'xc'), (50, 'l'), (40, 'xl'), (10, 'x'), (9, 'ix'), (5, 'v'), (4, 'iv'), (1, 'i'))
ROMAN_READ = str.maketrans(
    {'l': 'i', '1': 'i', '|': 'i', '!': 'i', 'j': 'i', 'y': 'v', 'u': 'ii', 'n': 'ii'}
)  # what OCR read for a roman number's letters


NOISE = r"[\s.,'’\-–—·•/|\[\]()*_~:;]"


def roman(v):
    out = ''
    for n, t in ROMAN:
        while v >= n:
            out += t
            v -= n
    return out


def wrong(t, v):
    """The figures of page number v that t gives otherwise, [(printed, read)], for a number of the same length; None for any other."""
    s, m = str(v), re.sub(NOISE, '', t).translate(MISREAD)
    return [(a, b) for a, b in zip(s, m) if a != b] if len(m) == len(s) and m.isdigit() else None


def reads(t, kind, v, slips=()):
    """OCR may have read the page's printed number as t: a letter for a figure, one wrong figure in three, only figures this
    book's OCR gets wrong so elsewhere (slips), or a part of it."""
    t = re.sub(NOISE, '', t)
    if kind == 'roman':
        return t.casefold().translate(ROMAN_READ) == roman(v)
    s, m, w = str(v), t.translate(MISREAD), wrong(t, v)
    return (
        m == s
        or w is not None
        and (len(s) >= 3 and len(w) == 1 or all(x in slips for x in w))
        or min(len(s), len(m)) >= 2
        and len(m) <= len(s) + 1
        and (m in s or s in m)
    )


def strangers(hidden, others, labels):
    """hidden: the lines the rules hide, others: the lines with a number near the top or bottom that they leave, each as bandlines.line()
    gives it with its 'edge' ('top' or 'bottom'). labels: {page: the page number the file gives it}. [(line, why)] in page order."""
    counts = collections.defaultdict(
        list
    )  # how far a number stands from its page's place in the file -> where that shows
    for x in hidden + others:
        for n in x['numbers']:
            if n['end']:
                counts[n['off']].append((x['page'], x['edge'], x['at']))

    def shown(off, x, far):
        return len(
            {
                p
                for p, e, a in counts.get(off, ())
                if 0 < abs(p - x['page']) <= far and e == x['edge'] and abs(a - x['at']) <= LEVEL
            }
        )

    def label(x):
        return runheads.value(labels.get(x['page']) or '')

    def due(x):
        return {(k, o + x['page']) for k, o in counts if o + x['page'] > 0 and shown((k, o), x, NEAR) >= SHOWN} | (
            {label(x)} - {None}
        )

    def ends(x):
        ws = x['text'].split()
        return {''.join(s) for n in range(1, min(len(ws), 3) + 1) for s in (ws[:n], ws[-n:])}

    def follows(x):
        return any(
            n['end']
            and (
                (n['kind'], n['value']) == label(x)
                or shown(n['off'], x, NEAR) >= 2
                or shown(n['off'], x, 10**6) >= SHOWN + 1
            )
            for n in x['numbers']
        )

    slipped = collections.defaultdict(
        set
    )  # (the figure printed, the one read) -> the pages where one figure of three is wrong so
    for x in hidden:
        ws = [wrong(t, v) for k, v in due(x) if k == 'arabic' and v >= 100 for t in ends(x)]
        for w in ws if [] not in ws else ():  # read right for one count: no slip for another
            if w and len(w) == 1:
                slipped[w[0]].add(x['page'])
    slips = {w for w, ps in slipped.items() if len(ps) >= 2}

    def own(x):
        return follows(x) or any(reads(t, *d, slips) for t in ends(x) for d in due(x))

    @functools.cache
    def same(p, q):
        return (
            same_letters(p, q) or len(p) >= 5 and p in q and len(q) - len(p) <= 4
        )  # with what OCR made of the page number

    alone = [
        x
        for x in hidden
        if len(''.join(c for t in x['text'].split() if not runheads.value(t) for c in t if c.isalpha())) < CASED
        and len(x['letters']) < SHORT
    ]
    ids = {id(x) for x in alone}
    words = [x for x in hidden if id(x) not in ids]
    said, known, unsure, out = collections.defaultdict(list), [], [], []
    for x in words:
        said[x['letters']].append(x)
    owned = {id(x) for x in words if own(x)}
    sure = [x for x in words if id(x) in owned]

    def larger_too(x):
        return (
            len(
                {
                    y['page']
                    for y in sure
                    if y['page'] != x['page']
                    and y['edge'] == x['edge']
                    and abs(y['at'] - x['at']) <= LEVEL
                    and y['size'] >= x['size'] / 1.02
                }
            )
            >= SHOWN
        )

    for x in words:

        def near(ys):
            return [
                y
                for y in ys
                if 0 < abs(y['page'] - x['page']) <= WORDS_NEAR
                and y['edge'] == x['edge']
                and abs(y['at'] - x['at']) <= LEVEL
            ]

        mates, w = near(said[x['letters']]), x['letters']
        if d := DIVISION.fullmatch(x['text'].strip()):
            mates = [y for y in mates if (e := DIVISION.search(y['text'])) and e[1].casefold() == d[1].casefold()]
        elif len(mates) < SHOWN:
            mates += [
                y
                for v, ys in said.items()
                if v != w
                and abs(len(v) - len(w)) <= max(4, len(v) // 9)
                and same(*sorted((v, w), key=lambda t: (len(t), t)))
                for y in near(ys)
            ]
        found = signs(x, usual(mates), {x['page'] - 1}) if len(mates) > 1 else []
        title = clear(
            [f for f in found if f != 'larger type' or not larger_too(x)]
        )  # one sign alone is mostly an OCR slip; so is a size that numbered heads have too
        bare = (
            mates
            and len({y['page'] for y in mates}) < SHOWN
            and not any(id(y) in owned for y in mates)
            and len({y['page'] for y in near(sure)}) >= SHOWN
        )  # a chart's label on two pages
        if id(x) in owned or mates and not title and not bare:
            known.append(x)
        else:
            unsure.append((x, title))
    for x, title in unsure:
        like = [
            y for y in known if y['page'] != x['page'] and y['edge'] == x['edge'] and abs(y['at'] - x['at']) <= HEIGHT
        ]
        fit = {
            y['page']
            for y in like
            if y['capitals'] == x['capitals'] and max(y['size'], x['size']) <= LARGER * min(y['size'], x['size'])
        }
        numbered = 2 * sum(any(n['end'] for n in y['numbers']) for y in like) >= len(like)
        foreign = any(n['end'] for n in x['numbers'])  # "Chapter 6" above its title
        if title or len(fit) < SHOWN or numbered or foreign:
            out.append((x, 'words'))
    for x in alone:
        if not re.search(r'\w', x['text']) or own(x):
            continue
        if (
            x['numbers']
            or sum(y['text'] == x['text'] and y['page'] != x['page'] and abs(y['at'] - x['at']) <= LEVEL for y in alone)
            < 2
        ):
            out.append((x, 'number'))
    ids = {id(x) for x, _why in out}
    heads = collections.defaultdict(set)
    for x in hidden:
        if x.get('heading'):
            heads[x['letters']].add(x['page'])
    out += [
        (x, 'heading')
        for x in hidden
        if x.get('heading') and id(x) not in ids and len(heads[x['letters']] - {x['page']}) < 2
    ]
    return sorted(out, key=lambda r: (r[0]['page'], r[0]['edge'], r[0]['at']))


def label_of(t):
    """('chapter', 10) of a chapter's or part's label that stands alone on its line, or None."""
    m = LABEL.fullmatch(t.strip())
    if not m:
        return None
    n = m[2].casefold()
    v = int(n) if n.isdigit() else WORDS.index(n) + 1 if n in WORDS else (runheads.value(n) or (0, 0))[1]
    return (m[1].casefold(), v) if n.isdigit() or n in WORDS or roman(v) == n else None


def joined_label(text: str) -> tuple[str, int] | None:
    """("part", 1) of "PARTI": what may be a label that lost its space, and may be a name or a word in capitals. stays() asks for more."""
    match = JOINED.fullmatch(text.strip())
    return label_of(f'{match[1]} {match[2]}') if match else None


def _labels_in(text: str) -> set[tuple[str, int] | None]:
    """The label that a line gives, with or without its space, alone or beside a page number."""
    words = text.split()
    ways = [words]
    if words and runheads.value(words[0]):
        ways.append(words[1:])
    if len(words) > 1 and runheads.value(words[-1]):
        ways.append(words[:-1])
    return {label_of(' '.join(way)) or joined_label(' '.join(way)) for way in ways} - {None}


def _in_a_series(label: tuple[str, int], page: int, there: list[dict[str, Any]]) -> bool:
    """The same place on another page holds the next, or an earlier, label of the kind: "PART II" some pages after "PARTI"."""
    word, number = label
    for other in there:
        found = label_of(other['text']) or joined_label(other['text'])
        if found and found[0] == word and found[1] != number and (found[1] > number) == (other['page'] > page):
            return True
    return False


def stays(line: dict[str, Any], lines: list[dict[str, Any]]) -> bool:
    """The line, one that strangers() names, is the label of a chapter or part, and no other page of the book shows that label with the same
    number in the same place, alone or beside a page number: it is the text's own label, and no running head. A label that lost its space ("PARTI")
    could also be a name: it counts only when another page has a label of the same kind there, with a number that fits the order of the pages.
    lines: every line, hidden or not, that strangers() got."""
    label = label_of(line['text'])
    joined = None if label else joined_label(line['text'])
    if not (label or joined):
        return False
    there = [
        x
        for x in lines
        if x['page'] != line['page'] and x['edge'] == line['edge'] and abs(x['at'] - line['at']) <= LEVEL
    ]
    if any((label or joined) in _labels_in(x['text']) for x in there):
        return False
    return bool(label) or _in_a_series(joined, line['page'], there)


NAMED = 12  # lines named in the finding; review.md names every one
WHY = {
    'number': "its number doesn't follow the page numbers on the pages around it",
    'words': "its words don't look like a running head of the pages around it",
    'heading': 'the PDF tags it as a heading',
}
LISTED = "Lines hidden by the AI's rules that may be part of the text: "  # the finding's first words (lib/topics.py, lib/plainwhy.py)
KEPT = 'Chapter and part labels that screen readers read: '  # the same when every line named is one ("… kept readable" in results saved before 2026-12-25)


def named(odd, pg):
    """odd: apply.py's log['hidden_odd'], pg: how a page is written. (the finding, what it says of the lines and what a person does)."""
    lines, labels = [x for x in odd if not x.get('kept')], [x for x in odd if x.get('kept')]
    one = len(lines) == 1

    def count(xs):
        n = len({x['page'] for x in xs})
        return f'{len(xs)} line{"" if len(xs) == 1 else "s"} on {n} page{"" if n == 1 else "s"}'

    def said(xs):
        return '; '.join(
            f'{pg(x["page"])} "{x.get("part") or x["text"]}"' + (' (not tagged)' if x.get('untagged') else '')
            for x in xs[:NAMED]
        ) + (f'; and {len(xs) - NAMED} more' if len(xs) > NAMED else '')

    whys = ', or '.join(t for w, t in WHY.items() if any(x['why'] == w for x in lines))
    out = []
    if lines:
        bare = [x for x in lines if x.get('untagged')]
        out.append(
            f'{said(lines)}. {"It was" if one else "Each was"} hidden as a running head or page number, but {whys}. Compare {"the" if one else "each"} line with the page.'
            + (
                ' If it belongs to the text, select "Let screen readers read this line" beside it in "Review again". If it doesn\'t, select "Let screen readers skip this line", and it is no longer listed.'
                if len(bare) < len(lines)
                else ''
            )
            + (
                ' A line that is not fully tagged has no button there: if it belongs to the text, add a tag for it in the PDF by hand.'
                if 0 < len(bare) < len(lines)
                else ' If it belongs to the text, add a tag for it in the PDF by hand, because it is not fully tagged.'
                if bare
                else ''
            )
        )
    if labels:
        one = len(labels) == 1
        out.append(
            f'{"Another" if lines and one else "Other" if lines else "A" if one else "Some"} line{"" if one else "s"} that a hiding rule names {"is" if one else "are"} not hidden, because {"it looks" if one else "they look"} like the label of a chapter or part: '
            f'{said(labels)}. If {"it" if one else "one"} is a running head, select "Let screen readers skip this line" beside it in "Review again".'
        )
    return (LISTED + count(lines) if lines else KEPT + count(labels)), ' '.join(out)
