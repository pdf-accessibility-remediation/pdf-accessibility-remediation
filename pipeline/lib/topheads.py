"""lib/topheads.py: which short lines at the top or bottom of a page are running heads or page numbers, and which may be headings (#227).

A heading can be the first line of a page, where running heads stand. So a line there is judged by what its whole printed line shows, not by
its place alone. It only judges: the audit lists a possible heading for the AI, and counts the lines it leaves out with their reason.

    judge(lines, headings)   {id(line): 'running_head' | 'page_number' | 'unclear'}; a line that isn't in it shows no sign of either
    of_tag(tops, lines, told)   the same for a tag that holds one or more of the lines, or 'joined': a running head and other text in one tag

lines: edgelines.page_lines() of every page, with those of the text the file already hides. `hidden` marks these, where the caller
knows it. headings: [(page, text)] of the headings and the lines that look like one.
Two things tell a running head: its page's own number, or the same words at the same edge of the pages around it. A line is unclear when only one sign speaks for a running head and nothing settles it. Only the outermost line of an edge is judged
by its words: a family's name under the name of each plant comes back page after page too, and is no running head.
Words that come back are no proof either on every second page when the pages between carry no head at all ("Exercises" on PDF 2, 4 and 6), nor
in one of many numbered entries whose names differ ("25. Poi", "28. Poi"): such a line is unclear, so the AI gets it with its mark.
"""

import collections, re, statistics
from typing import Any

from lib import bandlines, pagenums, runheads

NEAR, MIN = runheads.NEAR, 2  # pages each way; other pages there that must agree
NEXT = 2  # a running head stands on the next page or the one after it too; "Exercises" that opens a page now and then doesn't
PLACE = 8  # pt: how far apart one running head stands on two pages of a skewed scan
LETTERS = 3  # letters a line needs before its words can be compared (two of Chinese, Japanese or Korean)
SURE, SURE_LABEL = (
    10,
    100,
)  # a lower number can also be a chapter's or an entry's own ("1 Introduction" on page 1, "Appendix 12")
ENTRY = re.compile(r'\s*\d+[.)]\s+[^\W\d]')  # "23. Abutilon": how an entry's number is printed, seldom a page's
TEXT = 40  # letters: a line this long at a page's edge is the text's own when its words don't come back, and so is one that opens with a small letter
UNREAD = re.compile(r'\(cid:\d+\)')  # a letter whose font gives it no character
MARKS = {'unclear': '', 'joined': ', after a running head'}  # what the digest says beside the edge a line stands at
FORMAT = (
    '. edge: the line stands at that edge of its page and may be a running head or a page number: decide it from its words, its page and its neighbors. '
    '"after a running head": the tag holds the running head and other text. When that text is a heading, retype the tag and hide the running head with a text rule'
)


def _letters(t):
    return sum(1 + (c > '⺀') for c in t if c.isalpha())


def _own(rows):
    """{page: how far the page numbers around it stand from the pages' places in the file}: what tells a page number from an exhibit's. They
    are read from the outermost lines, and a second count that runs along beside them ("Exhibit 15", "Exhibit 16") isn't one. Nor is a count that
    only stands beside words that never come back ("23. Abutilon", one plant to a page) where numbers alone on their lines give the pages another one."""
    at, alone, worded = (collections.defaultdict(set) for _ in range(3))
    heads = collections.defaultdict(lambda: collections.defaultdict(set))
    for xs in rows.values():
        for x in xs:
            for n in x['numbers']:
                if n['end']:
                    at[tuple(n['off'])].add(x['page'])
                if n['end'] and pagenums.number(x['text']):
                    alone[tuple(n['off'])].add(x['page'])
                elif n['end'] and _letters(x['text']) >= LETTERS:
                    off = tuple(n['off'])
                    ws, number = _read(x, {off})
                    worded[off].add(x['page'])
                    if number is not None and (
                        len(ws) > 1 or x['text'].split()[-1] == ws[0]
                    ):  # else a label with its own number, such as "Exhibit 15"
                        heads[off][''.join(c for c in ' '.join(ws).casefold() if c.isalpha())].add(x['page'])
            if _letters(x['text']) >= LETTERS and not pagenums.number(x['text']):
                break

    def near(ps, p):
        return sum(0 < abs(q - p) <= NEAR for q in ps)

    seen = collections.defaultdict(dict)
    for off, ps in at.items():
        for p in {q for p in ps for q in range(p - NEAR, p + NEAR + 1)}:
            n = near(ps, p)
            if n >= MIN:
                seen[p][off] = n
    out = {}
    for p, offs in seen.items():
        proven = {o for o in offs if near(alone[o], p) >= MIN}
        words = {
            o for o in offs if near(worded[o], p) >= MIN and not any(near(ps, p) >= MIN for ps in heads[o].values())
        }
        out[p] = {
            o
            for o, n in offs.items()
            if 2 * n >= max(m for (kind, _), m in offs.items() if kind == o[0])
            and (o in proven or o not in words or not any(o[0] == k for k, _ in proven))
        }
    return out


def _read(x, own):
    """(the line's words without the page's own number, that number or None; 0 when OCR misread its figures, see bandlines.without_page)."""
    ws = x['text'].split()
    for kind, off in sorted(own):
        v = x['page'] + off
        if kind == 'arabic':
            rest, had = bandlines.without_page(x, off)
            if had:
                return rest, v if sum(c.isdigit() for c in x['text']) > sum(c.isdigit() for w in rest for c in w) else 0
            if v >= SURE_LABEL and len(ws) > 1 and runheads.value(ws[-1]) == (kind, v):
                return ws[:-1], v
        elif len(ws) > 1:
            if runheads.value(ws[0]) == (kind, v):
                return ws[1:], v
            if runheads.value(ws[-1]) == (kind, v) and not bandlines.NAMED.fullmatch(re.sub(r'\W', '', ws[-2])):
                return ws[:-1], v
    return ws, None


def _lone(x, own):
    """A number alone on its line that fits the pages around it, also when OCR misread its figures ("Ill" for 111)."""
    alone = {**x, 'text': '- ' + ''.join(x['text'].split())}
    return (
        pagenums.number(x['text'])
        and any(tuple(n['off']) in own for n in x['numbers'])
        or any(kind == 'arabic' and bandlines.without_page(alone, off)[1] for kind, off in own)
    )


def _look(x, own):
    ws, number = _read(x, own)
    label = len(ws) > 1 and bandlines.NAMED.fullmatch(re.sub(r'\W', '', ws[-2]))
    return {
        **x,
        'line': x,
        'own': number,
        'words': ''.join(c for c in ' '.join(ws).casefold() if c.isalpha()),
        'inside': [v for w in ws if (v := runheads.value(w))],
        'odd': number is None and not label and any(n['end'] for n in x['numbers']),
    }  # a number at its end that no page around it confirms


def _same(a, b):
    """The same words, and the same numbers inside them ("Lesson 3" isn't "Lesson 4"). A number at its end may be the page's, misread."""
    return bandlines.same_letters(a['words'], b['words']) and (
        a['inside'] == b['inside'] or a['odd'] and bool(b['own'])
    )


def _near(at: dict[tuple[int, str], list[dict[str, Any]]], page: int, where: str) -> list[dict[str, Any]]:
    """The outermost lines at this edge on the page and on the pages around it."""
    return [line for near in range(page - NEAR, page + NEAR + 1) for line in at.get((near, where), ())]


def _of_text(line: dict[str, Any]) -> bool:
    """The line looks like the text's own: long, or it opens with a small letter."""
    text = line['text'].strip()
    return _letters(text) >= TEXT or text[:1].islower()


def _comes_back(line: dict[str, Any], near: list[dict[str, Any]]) -> bool:
    """The line's words stand at the same height on another page too, as a running head's do, however long it is."""
    return any(
        other['page'] != line['page'] and abs(other['at'] - line['at']) <= PLACE and _same(line, other)
        for other in near
    )


def _has_number(page: int, where: str, rows: dict[tuple[int, str], list[dict[str, Any]]]) -> bool:
    """A number stands alone on a line at this edge of the page."""
    return any(pagenums.number(line['text']) for line in rows.get((page, where), ()))


def _carries_head(
    page: int,
    line: dict[str, Any],
    at: dict[tuple[int, str], list[dict[str, Any]]],
    rows: dict[tuple[int, str], list[dict[str, Any]]],
) -> bool:
    """The page has a running head at the line's height, or a number alone where the line's own page has none. A line there is a head
    when the file hides it already, when its words come back, or when it is too short to be the text's own."""
    where = line['where']
    for other in at.get((page, where), ()):
        if abs(other['at'] - line['at']) > PLACE:
            continue
        if other.get('hidden') or not _of_text(other) or _comes_back(other, _near(at, page, where)):
            return True
    return _has_number(page, where, rows) and not _has_number(line['page'], where, rows)


def _has_word(line: dict[str, Any]) -> bool:
    """A heading has a whole word. An ornament drawn with a font can be read as letters ("hn hk io il", "(cid:2)")."""
    text = UNREAD.sub('', line['text'])
    return bool(re.search(r'[^\W\d_]{3}', text)) or not text.isascii()


def _bare_between(
    line: dict[str, Any],
    mates: list[dict[str, Any]],
    at: dict[tuple[int, str], list[dict[str, Any]]],
    rows: dict[tuple[int, str], list[dict[str, Any]]],
) -> bool:
    """The line has a word and no page number, stands on no two pages in a row, and no page between two of them carries a head. A book
    with other heads on its right-hand pages fails this."""
    if not _has_word(line) or any(own['own'] is not None for own in (line, *mates)):
        return False
    pages = sorted({line['page'], *(mate['page'] for mate in mates)})
    if any(after - before < 2 for before, after in zip(pages, pages[1:])):
        return False
    between = set(range(pages[0] + 1, pages[-1])) - set(pages)
    return not any(_carries_head(page, line, at, rows) for page in between)


def _name(line: dict[str, Any]) -> str:
    """The line's letters alone: an entry's name without its number."""
    return ''.join(c for c in line['text'].casefold() if c.isalpha())


def _named_again(line: dict[str, Any], near: list[dict[str, Any]]) -> bool:
    """One of the book's numbered entries, whose name another entry has too: most entries around it have names that come back nowhere.
    near: _near() of the line. "101. Useful Plants" and "102. Origins", page after page, are running heads."""
    if not ENTRY.match(line['text']):
        return False
    names = collections.Counter(_name(other) for other in near if ENTRY.match(other['text']))
    once = sum(count == 1 for count in names.values())
    return once >= MIN and 2 * once >= names.total()


def judge(lines, headings=()):
    told, rows, first, under = {}, collections.defaultdict(list), [], []
    for x in sorted(lines, key=lambda x: x['at']):
        rows[(x['page'], x['where'])].append(x)
    own = _own(rows)
    for (page, _where), xs in rows.items():
        mine, out = own.get(page, set()), False
        for x in xs:
            if _lone(x, mine):
                told[id(x)] = 'page_number'
            elif _letters(x['text']) >= LETTERS and not pagenums.number(x['text']):
                (under if out else first).append(_look(x, mine))
                out = True
            elif pagenums.number(x['text']) and not out:
                told[id(x)] = 'unclear'  # it may be a chapter's
    at = collections.defaultdict(list)
    sure, rest = [], []
    for a in first:
        at[(a['page'], a['where'])].append(a)
    for a in first:
        around = _near(at, a['page'], a['where'])
        mates = [b for b in around if b['page'] != a['page'] and abs(b['at'] - a['at']) <= PLACE and _same(a, b)]
        size = statistics.median(b['size'] for b in mates) if mates else a['size']
        first_page = all(b['page'] > a['page'] for b in mates)
        capitals = collections.Counter(b['capitals'] for b in mates if b['capitals']).most_common(1)
        if a['own'] is not None:
            head = (a['own'] >= SURE and not ENTRY.match(a['text']) or bool(mates)) and not (
                first_page and a['size'] > bandlines.TITLE_HEAD * size
            )
        else:
            head = (
                len({b['page'] for b in mates}) >= MIN
                and min(abs(b['page'] - a['page']) for b in mates) <= NEXT
                and not first_page
                and a['size'] <= bandlines.LARGER * size
                and not (capitals and a['capitals'] and capitals[0][0] != a['capitals'])
            )
        if head and mates and (_bare_between(a, mates, at, rows) or _named_again(a, around)):
            head = False
        if head:
            told[id(a['line'])] = 'running_head'
            sure.append(a)
        elif mates or a['own'] is not None or a['odd']:
            told[id(a['line'])] = 'unclear'
        else:
            rest.append(a)
    for a in under:  # a second line of the head: only its page's number tells
        if a['own'] is not None and a['own'] >= SURE:
            told[id(a['line'])] = 'unclear' if ENTRY.match(a['text']) else 'running_head'
    said = collections.defaultdict(set)
    for p, t in headings:
        said[''.join(c for c in t.casefold() if c.isalpha())].add(p or 0)
    for a in rest:  # its words come back nowhere: does it stand where the heads around it do, or say a heading again?
        heads = [b for b in sure if b['where'] == a['where'] and abs(b['page'] - a['page']) <= NEAR]
        placed = (
            len(heads) > MIN
            and abs(statistics.median(b['at'] for b in heads) - a['at']) <= bandlines.HEIGHT
            and a['size'] <= bandlines.LARGER * statistics.median(b['size'] for b in heads)
        )
        if placed or any(0 < a['page'] - p <= NEAR for p in said.get(a['words'], ())):
            told[id(a['line'])] = 'unclear'
    return told


def line_at(top, lines):
    """The printed line a character stands on, by where it starts. lines: one page's, each with 'top' and 'bottom'."""
    return next((x for x in lines if x['top'] - 0.1 <= top < x['bottom']), None)


def of_tag(tops, lines, told):
    """tops: where the tag's characters start."""
    found = {id(x): told.get(id(x)) for t in tops if (x := line_at(t, lines)) is not None}.values()
    out = [f for f in found if f in ('running_head', 'page_number')]
    if out and len(out) == len(found):
        return 'running_head' if 'running_head' in out else 'page_number'
    return 'joined' if out else 'unclear' if 'unclear' in found else None
