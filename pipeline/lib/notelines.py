"""Numbered endnotes read from their printed lines (#227). An auto-tagger has no tag for a note: it gives a scanned book's
notes as lists whose items cut across the printed notes, or as paragraphs. This module only reads: it says which printed
lines are one note, told by the run of the numbers (each note one more than the last, or 1 again under a new subheading)
and by where the numbers stand on the page. apply.py writes the tags, verify.py reads the result again with the same rules.
Nothing here changes or repairs text: a number OCR misread ("I." for 1, "2 1" for 21) is only recognised as the one expected."""

import collections, difflib, math, re, statistics
from collections.abc import Callable, Collection, Iterable
from typing import Any
from lib import backmatter

STRICT = re.compile(r'^[\[(]?\s?(\d(?:\s?\d){0,2})\s?([.,)\]:-]?)(?=\s|$|[^\d\s.,:)\]–—-]|(?<=\.)1\s[a-z])')
LETTERED = re.compile(r'^(\d{1,3})\s?([a-d])\s?[.)]\s')  # "9a.": a note added after note 9
LOOSE = re.compile(
    r'^[\[(]?\s?([0-9IilL|!\]OoQSsBZzGgqbtTJA](?:\s?[0-9IilL|!\]OoQSsBZzGgqbtTJA]){0,2})\s?([.,)\]:])(?=\s|$|[^\d\s])'
)
AS_DIGIT = {
    **{c: '1' for c in 'IilL|!]tTJ'},
    **{c: '0' for c in 'OoQ'},
    **{c: '5' for c in 'Ss'},
    'B': '8',
    'Z': '2',
    'z': '2',
    'G': '6',
    'b': '6',
    'g': '9',
    'q': '9',
    'A': '4',
}
# a heading that names the notes with something beside them: "Notes and References", "References and Notes", "Chapter Notes"
_WITH = r'(?:references?|sources?|bibliography|citations?|abbreviations?|comments?|further\s+reading)'
_BEFORE = rf'(?:(?:chapter|source|reference|{_WITH}\s+(?:and|&))\s+)?'
_AFTER = rf'(?:\s+(?:and|&)\s+{_WITH})?'
_NOTES = rf'(?:{_BEFORE}|end\s?)notes?{_AFTER}(?:\s+(?:to|on|for)\b.{{0,60}})?'
_SPELLED = r'one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty'
HEADING = re.compile(
    rf'^(?:{_NOTES}|'
    r'(?:chapter|part|section|book)\s+(?:[\divxlc]+|'
    + _SPELLED
    + r'|[^\W\d_]{1,3}\s?[^\W\d_]{1,3})\b(?!\s?[;,)]).{0,80}|introduction|preface|prologue|epilogue|conclusions?|'
    r'afterword|foreword|appendix(?:\s+\w{1,4})?)\W*$',
    re.I,
)
NOTES_HEAD = re.compile(rf'^{_NOTES}\W*$', re.I)
NOTES_LINE = re.compile(
    rf'^(?:{_BEFORE}|e\s?n\s?d\s?)n\s?o\s?t\s?e\s?s?{_AFTER}' r'(?:\s(?:to|on|for)\b.{0,60}|\s?[:.–—-].{0,60}|\W*)$',
    re.I,
)  # the same, its letters set apart ("N O T ES") or its chapter named ("NOTES: Welcome")
RUNNING = re.compile(r'^(?:\d{1,4}\s*)?[^\w]*(?:end\s?)?notes?\b.{0,60}$|^\d{1,4}$|^[ivxlc]{1,7}$', re.I)
PAGE_NO = re.compile(r'^\d{1,4}\s+(?=\D)|(?<=[^\d\s])\s+\d{1,4}$')  # the page number beside a running head
SENTENCE_END = re.compile(r'[.!?)\]"”’\'*\d]\s*$')
GAP_MAX = 3  # numbers in a row that may be unread; past this the sequence is broken
NOTES_MIN = 5  # fewer numbered notes than this: not told apart from an ordinary list
UNREAD_MAX = 0.10  # more than this share of the notes not told apart refuses the section
NOTE_LINES_MAX = 150  # a note read longer than this many lines: the numbers were misread
CARRIED_MAX = 12  # the last note's lines taken over a page end, where no number follows to close it
CENTRED = 30.0  # a numbered chapter title ("4. New Theories") stands this far in from the note numbers
INTRO_MAX = 12  # lines of introduction between the "Notes" heading and note 1
X_TOL = 7.0  # a note's number stands this close to the page's other note numbers (right-aligned ones shift)
TAIL_PAGES = 12  # pages read past the last notes page: where its last note ends, and whether more notes follow
NOT_READ = {
    'Figure',
    'Formula',
    'Table',
    'TOC',
    'TOCI',
    'Caption',
    'Form',
}  # tags whose text is never a note's: neither side reads it
READING = re.compile(
    r'^(?:(?:list\s+of\s+)?(?:works|sources|books)\s+(?:cited|consulted)|(?:selected|suggested|further|additional)\s+(?:readings?|sources|works))\W*$',
    re.I,
)  # a list of books by another name than backmatter.py's
NOTE_PAGES = 2  # the pages a note past the named ones may run on
CITES = re.compile(
    r'\b(?:ibid|idem|op\.\s?cit|loc\.\s?cit|see|cf|quoted|cited|pp?\.|ff?\.|fol|n\.\s?\d)', re.I
)  # what a note says of its source, beside backmatter.bib_signal()
LIST_MIN, LIST_LOOK = 5, 8  # numbered pieces in a row that show another kind of list, and how many are looked at
TAIL_NEXT = 2  # the next number closes the last note only this many pages past the range, or sooner
# the notes a chapter ends with, under a "Notes" heading of their own (chapter=True)
CHAPTER_MIN = 1  # the heading and a count from 1 tell them apart, so one note is enough
CHAPTER_LABEL = re.compile(
    r'^\W*(?:(?:(?:chapter|part)\s*)?(?:\d{1,3}|[ivxl]{1,6})|appendix(?:\s+(?:\d{1,3}|[ivxl]{1,6}|[a-z]))?|'
    rf'(?:chapter|part|appendix)\s+(?:{_SPELLED})(?:[\s-]+(?:{_SPELLED}))?)\W*$',
    re.I,
)  # a chapter's number above its title
NAMED_LABEL = re.compile(r'^\W*(?:chapter|part|appendix)\b', re.I)  # one that says so: a number alone may be the page's
NAMED_HEAD = re.compile(
    rf'^\W*(?:chapter|appendix)\s+(?:\d{{1,3}}|[ivxl]{{1,6}}|{_SPELLED}|(?-i:[A-Z]))\b', re.I
)  # the same in the heading itself: "Appendix D"
FEW_LINES = 5  # on a page with no more lines than this, two numbers can look like the margin
PAGE_OFFSET = 40  # a figure this far below its PDF page is no page number: front matter is shorter
JOINED = {'n': 11}  # figures an OCR runs together into one letter ("n." for 11.)
NO_DATE = re.compile(r'^\W*n\s?\.\s?[dps]\s?\.')  # but not in "n. d.", "n. p." and "n. s."
MAYBE = re.compile(
    r'^[\[(]?\s?([^\s.,;:()\[\]]{1,3}|[^\s.,;:()\[\]]\s[^\s.,;:()\[\]])\s?[.)\]]\s+(\S)'
)  # a short mark where a note's number would be
NOT_NUMBERS = {
    'cf',
    'ed',
    'eds',
    'id',
    'no',
    'nos',
    'vol',
    'p',
    'pp',
    'st',
    'dr',
    'mr',
    'mrs',
    'ms',
    'fig',
    'see',
    'op',
    'etc',
    'rev',
    'vs',
}
CLOSED = re.compile(
    r'[.!?]["”’\')\]]*\s*$'
)  # a sentence's end, more strictly than SENTENCE_END: no bare figure or quote mark

SAID = {
    'table_inside': 'a table stands between the heading and the next one',
    'text_after': 'other text follows the last note before the next heading',
    'not_chapter_end': "the heading may not be the one at a chapter's end",
    'not_from_one': 'the first number read is not 1',
    'two_counts': 'more than one count of notes was read',
    'no_lines': 'no printed line could be read on them',
    'has_note_tags': 'they already have note tags',
    'no_numbered_notes': 'no numbered notes were found',
    'few_notes': f'fewer than {NOTES_MIN} numbered notes were found',
    'numbers_not_read': 'too many of the note numbers could not be read',
    'starts_inside_text': 'other text stands before the first note',
    'runs_into_range': "they go on into the pages the AI named as the book's notes",
    'other_text_between': 'too much of the text between the notes does not belong to one',
    'spoken_text': 'a tag there has spoken text or alt text',
    'list_spoken_text': 'a list there has spoken text or alt text',
    'list_shape': 'a list there holds tags that must stay whole',
    'list_languages': 'a list there is in two languages',
    'list_items': 'a list there could not be taken apart',
    'list_outside_section': 'a list there also holds text of another page',
    'notes_cannot_move': 'too many of the notes share a piece of text with the note beside them',
    'mixed_container': 'their tags stand in different parts of the document',
    'named_elsewhere': 'a bookmark, a link or another tag points at a tag there',
    'container_emptied': 'a part of the document would be left empty',
    'containers_out_of_order': 'their tags do not follow the printed order',
    'stm_refusal': 'their text is drawn in a way that could not be moved safely',
}

# where reach() took the notes to end
REACH_SAID = {
    'back_matter': 'a bibliography, an index or another part of the back matter begins there',
    'heading': 'another heading stands there',
    'text': 'text that belongs to no note stands there',
    'restart': 'the numbers start again there, under no chapter title',
    'layout': 'the numbers there stand or look different from those of the notes',
    'unlike': 'the numbered list there does not read like the notes',
    'entries': 'the numbered list there reads as a bibliography',
    'apart': 'more than a page without a note follows',
}


def number(t):
    """(value, sure, has punctuation) of the number a line opens with, or None. sure: digits only."""
    m = STRICT.match(t)
    if m:
        return int(re.sub(r'\s', '', m.group(1))), True, bool(m.group(2))
    m = LOOSE.match(t)
    if m:
        d = ''.join(AS_DIGIT.get(c, c) for c in re.sub(r'\s', '', m.group(1)))
        if d[0] != '0':
            return int(d), False, True
    return None


def _caps(t):
    """A numbered subheading in capitals ("4. REPORTS OF THE …"), not a note."""
    w = re.sub(r'^\W*\d+\W*', '', t)
    return (
        len(t) <= 80
        and sum(c.isalpha() for c in w) >= 8
        and sum(c.isupper() for c in w) >= 0.9 * sum(c.isalpha() for c in w)
    )


def _straight(ls):
    """Do the lines already stand on one or two left edges (the margin and an indent)? _slant alone takes a page with many
    indented lines and few on the margin for a slanted one, and moves its numbers apart."""
    xs = sorted(l['x'] for l in ls)

    def best(v):
        return max(([x for x in v if a <= x <= a + 2.0] for a in v), key=len, default=[])

    one = best(xs)
    two = best([x for x in xs if x not in one])
    return len(one) + len(two) >= 0.8 * len(xs)


def _xs(lines):
    """Each line's left edge, a slanted page column straightened."""
    out, cols = {}, collections.defaultdict(list)
    for l in lines:
        cols[l['pg'], l['col']].append(l)
    for ls in cols.values():
        b, t0 = 0.0 if _straight(ls) else backmatter._slant(ls), min(l['top'] for l in ls)
        for l in ls:
            out[id(l)] = l['x'] - b * (l['top'] - t0)
    return [out[id(l)] for l in lines]


def _running(lines, txt):
    """A page's running head or page number left as text: its first or last line, with "Notes" or a number alone."""
    out, by_pg = set(), collections.defaultdict(list)
    for i, l in enumerate(lines):
        by_pg[l['pg']].append(i)
    first = min(by_pg, default=None)
    for pg, ii in by_pg.items():
        if len(ii) < 3:
            continue
        for i in (min(ii, key=lambda i: lines[i]['top']), max(ii, key=lambda i: lines[i]['bottom'])):
            t = txt[i]
            if (
                RUNNING.match(t)
                and not (pg == first and NOTES_HEAD.match(t))
                or backmatter.running_head(t)
                or PAGE_NO.search(t)
                and notes_head(t)
            ) and len(t) <= 80:
                out.add(i)
    return out


def _next_letter(t, n):
    """The letter a note added after the note that opens with t would have: a, or the one after t's own ("9a." is followed by "9b.")."""
    m = LETTERED.match(t)
    return chr(ord(m.group(2)) + 1) if m and int(m.group(1)) == n else 'a'


def _chain(lines, txt, xs, head, skip, near=None, chapter=False):
    """[(line, number, unread before it, restart)]: the lines a note starts on. near(i): the number stands where the page's
    other note numbers stand (None on the first reading). chapter: figures run together into a letter (JOINED) count where
    the number they stand for is the one expected."""
    num = [None if i in skip or i in head else number(t) for i, t in enumerate(txt)]
    N = len(lines)
    starts, caps, n, fresh = [], set(), None, True  # fresh: a heading since the last note

    def ok(i, sure):
        return (near is None or near(i)) and (sure or near is not None)

    def comes(i, want, stop):  # the next number read after line i that is one of want, before one of stop
        for j in range(i + 1, min(N, i + 160)):
            v = num[j]
            if v is None or not ok(j, v[1]):
                continue
            if v[0] in want:
                return True
            if v[0] in stop and v[1]:
                return False
        return False

    for i in range(N):
        if i in head:
            fresh = True
            continue
        v = num[i]
        if v is None and chapter and near is not None and n is not None and i not in skip:
            m = MAYBE.match(txt[i])
            up = next((j for j in range(i - 1, -1, -1) if j not in skip), None)
            if (
                m
                and JOINED.get(m.group(1)) == n + 1
                and not m.group(2).isdigit()
                and not NO_DATE.match(txt[i])
                and near(i)
                and up is not None
                and SENTENCE_END.search(txt[up])
            ):
                v = n + 1, True, True
        if v is None:
            continue
        m = (
            LETTERED.match(txt[i]) if n is not None and near is not None else None
        )  # before the plain number: "9a." opens with a 9 too
        if m and int(m.group(1)) == n and m.group(2) == _next_letter(txt[starts[-1][0]], n) and near(i):
            starts.append((i, n, 0, False))
            continue
        val, sure, _ = v
        if n is not None and val == n + 1 and _caps(txt[i]) and comes(i, {1}, {val + 1}):
            caps.add(i)
            fresh = True
            continue
        if val == 1 and sure and near is not None and fresh and comes(i, {2}, {1}):
            starts.append((i, 1, 0, True))
            n = 1
            fresh = False
            continue
        if n is not None and val == n + 1 and ok(i, sure):
            starts.append((i, val, 0, False))
            n = val
            fresh = False
            continue
        named = (
            sure and i > 0 and i - 1 not in skip and HEADING.match(txt[i - 1])
        )  # right under a chapter's name: its only note, perhaps
        if val == 1 and ok(i, sure) and (comes(i, {2}, {1, (n or 0) + 1}) or (fresh and n is not None) or named):
            starts.append((i, 1, 0, True))
            n = 1
            fresh = False
            continue
        base = 0 if fresh and val <= GAP_MAX + 1 and not (n is not None and val > n) else n
        if (
            base is not None
            and sure
            and base + 1 < val <= base + 1 + GAP_MAX
            and ok(i, True)
            and comes(i, {val + 1}, {base + 1})
        ):
            starts.append((i, val, val - base - 1, base == 0))
            n = val
            fresh = False
    return starts, caps


def read_notes(units, heads, text_of, last=None, chapter=False, repeats=(), ends_at=None):
    """units: each run's characters (dicts with pg, x0, x1, top, bottom, text); heads: the indexes of units inside a heading's
    own tag, which stays as it is. last: the last page of the notes; units after it are read only to see where the last note
    ends and whether more notes follow. ends_at: (page, column, top) of a line on page `last` that ends the notes there; it and what
    follows it are read as if past that page. Returns {'groups': [{'kind', 'n', 'page', 'lines', 'paras': [[line, …], …]}],
    'of': {(unit, char): (group, para)}, 'why': None or the reason the section is refused (SAID), 'notes', 'unread',
    'headed': a "Notes" heading stands where they begin, 'z': the last note's group when it runs on past `last`,
    'after': the numbered notes that go on past `last`, 'not_read': the lines from a bibliography's or an index's heading past `last` on, 'ended_by': its text}. kind: 'note' one printed note; 'unsure' lines that hold a note whose
    number wasn't read (kept as paragraphs); 'head' a subheading; 'text' text before the first note or after the last;
    'running' a running head; 'beyond' what starts past `last`. chapter: the units are one chapter's own notes, from their
    "Notes" heading to what ends them (chapter_end); repeats: its units that repeat the heading on a later page. One note is then enough, and a mark after the last note that may be a misread number starts a group of its own ('unsure', 'maybe')."""
    lines = backmatter.read_lines(units, visual={c['pg'] for cs in units for c in cs if c.get('pg')})
    txt = [backmatter.norm(text_of(backmatter.line_chars(l, units))) for l in lines]
    if last is None:
        last = max((l['pg'] for l in lines), default=0)

    def none(why):
        return {
            'groups': [],
            'of': {},
            'why': why,
            'notes': 0,
            'unread': 0,
            'headed': False,
            'z': None,
            'after': None,
            'not_read': [],
            'ended_by': None,
        }

    if not any(l['pg'] <= last for l in lines):
        return none('no_lines')
    tagged = {i for i, l in enumerate(lines) if sum(1 for u, _ in l['chars'] if u in heads) * 2 > len(l['chars'])}
    over = {i for i, l in enumerate(lines) if any(u in repeats for u, _ in l['chars'])}
    tagged -= over
    run = (_running(lines, txt) - tagged) | over
    stop = (
        {i for i, t in enumerate(txt) if i not in run and backmatter.heading_kind(t)} if not chapter else set()
    )  # "Bibliography", "Index": the notes end there
    txt_, N = (
        txt,
        next((i for i in sorted(stop) if lines[i]['pg'] > last), len(lines)),
    )  # nothing past such a heading is read
    lines, txt, unread = lines[:N], txt[:N], lines[N:]
    ends = txt_[N] if N < len(txt_) else None
    tagged, run, stop = ({i for i in s if i < N} for s in (tagged, run, stop))
    at_cut = next(
        (
            i
            for i, l in enumerate(lines)
            if ends_at and (l['pg'], l['col']) == tuple(ends_at[:2]) and abs(l['top'] - ends_at[2]) < 1.0
        ),
        len(lines),
    )
    past = [l['pg'] > last or i >= at_cut for i, l in enumerate(lines)]
    xs = _xs(lines)
    first, _ = _chain(lines, txt, xs, tagged | stop, run)
    by = collections.defaultdict(list)
    for i, *_ in first:
        by[(lines[i]['pg'], lines[i]['col'])].append(xs[i])
    rows = collections.defaultdict(list)
    for i in range(N):
        if i not in run and i not in tagged:
            rows[(lines[i]['pg'], lines[i]['col'])].append(i)
    marg = {
        k: min((x for x in v if sum(1 for y in v if abs(x - y) <= 2.5) >= 2), default=min(v))
        for k, v in ((k, [xs[i] for i in ii]) for k, ii in rows.items())
    }
    mode = {k: statistics.median(v) for k, v in by.items()}
    offs = [mode[k] - marg[k] for k in mode if k[0] <= last and len(by[k]) >= 2 and len(rows[k]) > 1.3 * len(by[k])]
    usual = (
        statistics.median(offs) if offs else None
    )  # how far the numbers stand from the margin, where turnovers show it

    def near(i):
        k = (lines[i]['pg'], lines[i]['col'])
        if len(by.get(k, ())) >= 3:
            return abs(xs[i] - mode[k]) <= X_TOL
        if usual is None or k not in marg:
            return True
        if chapter and len(rows[k]) <= FEW_LINES and abs(xs[i] - min(xs[j] for j in rows[k]) - usual) <= X_TOL:
            return True  # two notes and one turnover
        return abs(xs[i] - marg[k] - usual) <= X_TOL or len(rows[k]) <= 1.3 * max(1, len(by.get(k, ())))

    starts, caps = _chain(lines, txt, xs, tagged | stop, run, near, chapter)
    at = {i: (v, gap, re_) for i, v, gap, re_ in starts}
    pitch = {}
    for k, ii in rows.items():
        d = [lines[b]['top'] - lines[a]['top'] for a, b in zip(ii, ii[1:]) if lines[b]['top'] > lines[a]['top']]
        pitch[k] = statistics.median(d) if d else 12.0
    right = {k: sorted(lines[i]['x1'] for i in ii)[int(0.9 * (len(ii) - 1))] for k, ii in rows.items()}

    def headlike(j, restart):
        k = (lines[j]['pg'], lines[j]['col'])
        t = txt[j]
        if HEADING.match(t):
            return True
        if (
            not restart
            or len(t) > 90
            or number(t)
            and t[:1].isdigit()
            and not _caps(t)
            and not (k in mode and xs[j] - mode[k] >= CENTRED)
            or SENTENCE_END.search(t)
            and not re.search(r'[a-z]{3}\d{0,2}$|\(.*\)$', t)
        ):
            return False
        wide = right[k] - marg[k]
        up = j - 1
        while up >= 0 and up in run:
            up -= 1
        apart = (
            up < 0
            or lines[up]['pg'] != lines[j]['pg']
            or lines[j]['top'] - lines[up]['top'] >= 1.35 * pitch[k]
            or up in head
        )
        return lines[j]['x1'] < right[k] - 0.08 * wide and (apart or xs[j] - marg[k] > 0.2 * wide)

    head = tagged | caps
    for i, v, gap, re_ in starts:
        j, got = i - 1, []
        while j >= 0 and j not in tagged and j not in at and len(got) < 3:
            if j in run:
                j -= 1
                continue
            got.append(j)
            j -= 1
        for n_ in range(len(got), 0, -1):  # the longest block of lines right above the number, its top line set apart
            blk = got[:n_]
            top = blk[-1]
            up = top - 1
            while up >= 0 and up in run:
                up -= 1
            apart = (
                up < 0
                or up in head
                or lines[up]['pg'] != lines[top]['pg']
                or lines[top]['top'] - lines[up]['top'] >= 1.35 * pitch[(lines[top]['pg'], lines[top]['col'])]
            )
            if (
                HEADING.match(txt[top])
                and txt[top][:1].isupper()
                and (re_ or apart and SENTENCE_END.search(txt[up]) and not txt[top].endswith('.'))
                or (re_ and all(headlike(x, True) or x is not top for x in blk) and headlike(top, True))
            ):
                if all(
                    len(txt[x]) <= 90 and not (x != top and SENTENCE_END.search(txt[x]) and txt[x].endswith('.'))
                    for x in blk
                ):
                    head |= set(blk)
                    break
    if not any(not past[i] for i in at):
        return none('no_numbered_notes')
    groups, cur = [], None

    def new(kind, i, n=None):
        groups.append({'kind': kind, 'n': n, 'page': lines[i]['pg'], 'paras': [[i]]})
        return groups[-1]

    off = lambda i: xs[i] - marg.get((lines[i]['pg'], lines[i]['col']), xs[i])
    prev = None
    for i in range(N):
        if past[i] and prev is not None and not past[prev] and cur is not None and cur['kind'] == 'text':
            cur = None  # the range ends here
        if i in run:
            new('running', i)
            continue
        if i in stop:
            cur = new('text', i)
            prev = i
            continue
        if i in tagged:
            new('heading', i)
            cur = None
            prev = i
            continue
        if i in head:
            if groups and groups[-1]['kind'] == 'head' and prev in head and past[prev] == past[i]:
                groups[-1]['paras'][0].append(i)
            else:
                new('head', i)
            cur = None
            prev = i
            continue
        if i in at:
            v, gap, _ = at[i]
            if past[i] and (cur is None or not past[cur['paras'][0][0]]):
                pass  # numbers not read past the range say nothing of the notes in it
            elif gap and cur is not None:
                cur['kind'] = 'unsure' if cur['kind'] == 'note' else cur['kind']
                cur['gap'] = gap
            elif gap:
                groups.append({'kind': 'gap', 'n': None, 'page': lines[i]['pg'], 'paras': [], 'gap': gap})
            m = LETTERED.match(txt[i])
            before = cur['n'] if cur is not None else None
            cur = new('note', i, v)
            prev = i
            if m and before == v:
                cur['letter'] = m.group(2)
            if gap:
                cur['after_gap'] = True
            continue
        if cur is None:
            cur = new('text', i)
            prev = i
            continue
        if prev is not None and _opens(lines, xs, off, i, prev, cur, usual, txt):
            cur['paras'].append([i])
        else:
            cur['paras'][-1].append(i)
        prev = i
    for g_ in groups:
        g_['lines'] = sum(len(p) for p in g_['paras'])
        if g_['paras'] and past[g_['paras'][0][0]] or g_['page'] > last:
            g_['was'], g_['kind'] = g_['kind'], 'beyond'
    notes = [g_ for g_ in groups if g_['kind'] in ('note', 'unsure')]
    z = notes[-1]
    zi = next(k for k, g_ in enumerate(groups) if g_ is z)
    nx = next(
        (
            g_
            for g_ in groups[zi + 1 :]
            if g_['kind'] not in ('running', 'heading', 'head') and g_.get('was') not in ('running', 'heading', 'head')
        ),
        None,
    )
    if not (
        nx is not None
        and nx.get('was') in ('note', 'unsure')
        and _follows(z, nx)
        and not nx.get('after_gap')
        and nx['page'] <= last + TAIL_NEXT
    ):
        nx = None
    # when no next number closes it, nothing marks where the last note ends: it goes no further than its own page, or a wide
    # gap on it, and only to the end of a sentence
    if nx is None:
        ll = [i for p in z['paras'] for i in p]

        def parts_(a, b):
            return (
                lines[a]['pg'] != lines[b]['pg']
                or lines[a]['col'] == lines[b]['col']
                and lines[b]['top'] - lines[a]['top'] >= 2.2 * pitch[(lines[b]['pg'], lines[b]['col'])]
            )

        def next_cut(a):
            return next((k for k in range(a, len(ll)) if parts_(ll[k - 1], ll[k])), None)

        cut = next_cut(1)
        if cut and lines[ll[cut]]['pg'] == lines[ll[cut - 1]]['pg'] + 1 and not SENTENCE_END.search(txt[ll[cut - 1]]):
            e_ = next_cut(cut + 1) or len(
                ll
            )  # cut by the page in mid-sentence: its few lines at the top of the next page
            para = {i: k for k, p in enumerate(z['paras']) for i in p}
            if (
                e_ - cut <= CARRIED_MAX
                and len({para[i] for i in ll[cut - 1 : e_]}) == 1
                and SENTENCE_END.search(txt[ll[e_ - 1]])
            ):
                cut = e_ if e_ < len(ll) else None
        if cut and SENTENCE_END.search(txt[ll[cut - 1]]):
            _cut(groups, zi, z, ll[:cut], ll[cut:], lines, past)
        elif cut:
            z['kind'] = 'unsure'
    for g_ in notes:
        if g_['lines'] > NOTE_LINES_MAX:
            g_['kind'] = 'unsure'
            g_['long'] = True
    stand = collections.defaultdict(list)  # where the numbers stand on each page
    for i in at:
        stand[(lines[i]['pg'], lines[i]['col'])].append(xs[i])
    stand = {k: statistics.median(v) for k, v in stand.items()}

    def there(i):
        k = (lines[i]['pg'], lines[i]['col'])
        return abs(xs[i] - stand.get(k, marg.get(k, xs[i]) + (usual or 0.0))) <= X_TOL

    paren = sum(1 for i in at if txt[i][:1] in '([') * 2 > len(
        at
    )  # the notes themselves are numbered "(1)": "(8)" may be the next one

    def point(i):
        return (
            chapter and not paren and txt[i][:1] == '(' and not there(i)
        )  # "(2)" at a line's start: a point of the note's own sentence

    for g_, fw in zip(notes, notes[1:] + [nx]):
        held = _numbers_inside(
            [txt[i] for i in [i for p in g_['paras'] for i in p][1:] if not point(i)],
            g_['n'],
            fw is not None and _follows(g_, fw) and not g_.get('gap'),
        )
        if held:
            g_['kind'] = 'unsure'
            g_['gap'] = max(g_.get('gap', 0), held)
    # a later line that opens with the note's own number, where the numbers stand: the number above it may be a date or a page
    # ("31 March 1920" in note 30), and this line the note
    for q, g_ in zip([None] + notes, notes):
        ii = [i for p in g_['paras'] for i in p]
        again = next(
            (
                v
                for i, v in ((i, number(txt[i])) for i in ii[1:] if i not in run)
                if v and v[0] == g_['n'] and v[1] and there(i)
            ),
            None,
        )
        if again is None:
            continue
        g_['kind'] = 'unsure'
        g_['again'] = True
        if (
            q is not None
            and not ((number(txt[ii[0]]) or (0, 0, False))[2] and not again[2])
            and q['kind'] == 'note'
            and _follows(q, g_)
        ):
            q['kind'] = 'unsure'
    # a new count with no subheading above it: the note before it may hold the subheading's words
    for a, b in zip(groups, groups[1:]):
        if (
            a['kind'] == 'note'
            and b['kind'] == 'note'
            and b['n'] == 1
            and not b.get('letter')
            and not SENTENCE_END.search(txt[a['paras'][-1][-1]])
        ):
            a['kind'] = 'unsure'
    ll = [i for p in z['paras'] for i in p]
    if z['kind'] == 'unsure' and past[ll[-1]]:
        _cut(
            groups, zi, z, [i for i in ll if not past[i]], [i for i in ll if past[i]], lines, past
        )  # it stays as it was
    if (
        chapter and z['kind'] == 'note'
    ):  # no next number shows that the last note is whole: a mark in it, or after it, where
        for g_ in groups[zi:]:  #   the numbers stand may be the next one's, misread
            if g_['kind'] not in ('note', 'text'):
                continue
            ii = [i for p in g_['paras'] for i in p]
            k = next(
                (
                    k
                    for k, i in enumerate(ii)
                    if i != ll[0]
                    and there(i)
                    and _maybe(txt[i])
                    and _ended(txt, lines, right, marg, ii[k - 1] if k else ll[-1], usual)
                ),
                None,
            )
            if k is None:
                continue
            rest, keep = (
                {
                    'kind': 'unsure',
                    'n': None,
                    'page': lines[ii[k]]['pg'],
                    'paras': [ii[k:]],
                    'lines': len(ii) - k,
                    'maybe': True,
                },
                set(ii[:k]),
            )
            g_['paras'] = [p for p in ([i for i in p if i in keep] for p in g_['paras']) if p]
            g_['lines'] = k
            groups.insert(next(q for q, x in enumerate(groups) if x is g_) + 1, rest)
            break
    sure = sum(1 for g_ in groups if g_['kind'] == 'note')
    bad = sum(1 + g_.get('gap', 0) for g_ in groups if g_['kind'] == 'unsure' and not g_.get('maybe')) + sum(
        g_.get('gap', 0) for g_ in groups if g_['kind'] in ('gap', 'text')
    )
    groups = [g_ for g_ in groups if g_['paras']]
    of = {}
    for gi, g_ in enumerate(groups):
        for pi, p in enumerate(g_['paras']):
            for i in p:
                for uk in lines[i]['chars']:
                    of[uk] = (gi, pi)
    t0 = next(k for k, g_ in enumerate(groups) if g_['kind'] in ('note', 'unsure'))
    loose = sum(g_['lines'] for g_ in groups[t0:] if g_['kind'] == 'text')
    inside = sum(g_['lines'] for g_ in groups[t0:] if g_['kind'] in ('note', 'unsure'))
    into = (
        t0 > 0
        and next((g_['kind'] for g_ in reversed(groups[:t0]) if g_['kind'] != 'running'), '') == 'text'
        and not groups[t0 - 1].get('gap')
    )
    if into:  # a few lines between the section's own "Notes" heading and note 1 are its introduction
        pre = [g_ for g_ in groups[:t0] if g_['kind'] != 'running']
        into = not (
            (
                chapter
                or NOTES_HEAD.match(txt[pre[0]['paras'][0][0]])
                and sum(g_['lines'] for g_ in pre if g_['kind'] == 'text') <= INTRO_MAX
            )
            and groups[t0]['n'] == 1
        )
    if chapter:  # what stands after the last note is not between two: the caller judges it
        t1 = max(k for k, g_ in enumerate(groups) if g_['kind'] in ('note', 'unsure'))
        loose = sum(g_['lines'] for g_ in groups[t0:t1] if g_['kind'] == 'text')
    counts = sum(1 for g_ in groups if g_['kind'] != 'beyond' and g_['n'] == 1 and not g_.get('letter'))
    least = CHAPTER_MIN if chapter else NOTES_MIN
    why = (
        ('no_numbered_notes' if chapter else 'few_notes')
        if sure < least
        else 'numbers_not_read'
        if bad > spare(sure + bad, chapter)
        else 'not_from_one'
        if chapter and groups[t0]['n'] != 1
        else 'two_counts'
        if chapter and counts > 1
        else 'starts_inside_text'
        if into
        else 'other_text_between'
        if loose > 0.25 * (loose + inside)
        else None
    )
    i0 = groups[t0]['paras'][0][0]  # a "Notes" heading or running head where the notes begin, its page number left out
    headed = any(notes_head(txt[i]) for i in range(N) if i <= i0 or i in run and lines[i]['pg'] == lines[i0]['pg'])
    ended = any(z['paras'][-1][-1] < i for i in stop)  # a bibliography or an index follows inside the range
    after = collections.Counter(g_['page'] for g_ in groups if g_.get('was') in ('note', 'unsure') and not ended)
    pgs = [] if not after or min(after) > last + TAIL_NEXT else [min(after)]
    while pgs and after.get(pgs[-1] + 1):
        pgs.append(pgs[-1] + 1)  # up to the first page where no note starts
    n_ = sum(after[p] for p in pgs)
    return {
        'groups': groups,
        'of': of,
        'why': why,
        'notes': sure,
        'unread': bad,
        'lines': sum(1 for x in past if not x),
        'loose': loose,
        'line_text': txt,
        'read': lines,
        'not_read': unread,
        'ended_by': ends,
        'usual': usual,
        'counts': counts,
        'least': least,
        'chapter': chapter,
        'headed': headed,
        'z': next((k for k, g_ in enumerate(groups) if g_ is z), None)
        if any(past[i] for p in z['paras'] for i in p)
        else None,
        'after': {'notes': n_, 'pages': [pgs[0], pgs[-1]]} if n_ and (nx is not None or n_ >= NOTES_MIN) else None,
    }


def same_title(t, titles):
    """Is t one of the book's chapter titles (letters only, lower case)? The notes repeat it, with or without its number, and an
    OCR may read it a little differently each time."""
    k = title_key(t)
    return len(k) >= 4 and any(
        k == q
        or len(q) >= 8
        and len(k) >= 8
        and (q.endswith(k) or k.endswith(q) or difflib.SequenceMatcher(None, k, q).ratio() >= 0.88)
        for q in titles
    )


def title_key(t):
    return re.sub(r'[\W\d_]', '', t).lower()


def reach(r, last, titles=(), noted=()):
    """How far the notes go, from a reading r (read_notes) of the pages the AI named and of those after them. titles: the
    chapter titles of the contents page and of the book's headings, as title_key gives them; noted: the pages with a "Notes"
    running head. The count is followed printed note by printed note: each number is one more than the last, or 1 again under a
    chapter's name or on a page of `noted`. It ends for good at a bibliography's or an index's heading, on the named pages too
    (unless a chapter's notes from 1 still follow there). Past them it also ends at any other heading, at a count that starts
    again under no such heading, at an appendix's, a glossary's or a like title, where the numbers or the type no longer stand as the
    notes' own do, and at a list that doesn't read like the notes: on the named pages such a line is no end, since many books begin each
    chapter's notes with a title that no heading names. On a page of `noted` a new count or a heading that names no chapter goes on only when
    what follows it looks and reads like the notes.
    Returns {'ends': [{'page', 'cut': where what follows them begins, or None, 'notes': past `last`}, …], the furthest first,
    then each chapter's end before it; 'stop': {'page', 'text', 'why'} or None}, or None when no note was read."""
    G, txt, read = r['groups'], r['line_text'], r['read']
    kind = lambda g: g.get('was') or (
        'text' if g['kind'] == 'beyond' else g['kind']
    )  # what the last note was cut from is text
    first = next((k for k, g in enumerate(G) if kind(g) in ('note', 'unsure')), None)
    if first is None:
        return None
    marg = {}
    for i, l in enumerate(read):
        marg.setdefault((l['pg'], l['col']), []).append(l['x'])
    marg = {
        k: min((x for x in v if sum(1 for y in v if abs(x - y) <= 2.5) >= 2), default=min(v)) for k, v in marg.items()
    }

    def l0(g):
        return read[g['paras'][0][0]]

    def text(g):
        return ' '.join(txt[i] for i in g['paras'][0])

    def off(l):
        return l['x'] - marg[l['pg'], l['col']]

    def back(t):  # a mark an OCR reading put before the title ("^Bibliography") doesn't hide it
        t = re.sub(r'^[\W_]+', '', t)
        return backmatter.heading_kind(t) or backmatter.end_matter(t) or READING.match(t)

    def ends_(t, p):
        return back(t) or p > last and backmatter.list_title(re.sub(r'^[\W_]+', '', t))

    def named(t):
        return bool(HEADING.match(t)) or notes_head(t) or same_title(t, titles)

    def more_named(k):  # a chapter's notes from 1 stand after G[k], still on the named pages
        return any(
            kind(h) in ('head', 'heading')
            and h['paras']
            and named(text(h))
            and next((g['n'] for g in G[j + 1 :] if kind(g) in ('note', 'unsure')), 0) == 1
            for j, h in enumerate(G)
            if j > k and h['page'] <= last
        )

    def size(g):
        return statistics.median(read[i]['bottom'] - read[i]['top'] for p in g['paras'] for i in p)

    own = [g for g in G if kind(g) == 'note' and g['page'] <= last]
    offs, sizes = [off(l0(g)) for g in own], [size(g) for g in own]

    def alike(gs):  # one page's notes stand and look as the notes of the named pages do
        if not own:
            return True
        o, z = statistics.median(off(l0(g)) for g in gs), statistics.median(size(g) for g in gs)
        return any(abs(o - x) <= X_TOL for x in offs) and any(abs(z - x) <= 0.12 * x for x in sizes)

    pages_ = collections.defaultdict(list)
    for g in G:
        if kind(g) in ('note', 'unsure') and g['page'] > last:
            pages_[g['page']].append(g)
    odd = {p for p, gs in pages_.items() if p not in noted and not alike(gs)}

    def words(g):
        return re.sub(r'^\W*\d[\d\s]*[.,)\]:]?\s*', '', text(g))

    def cites(g):
        return bool(CITES.search(words(g)) or backmatter.bib_signal(words(g)))

    def entry(g):
        return bool(backmatter.ENTRY_AUTHOR.match(words(g)))

    def share(f, gs):
        return sum(map(f, gs)) / max(len(gs), 1)

    cite_, entry_ = share(cites, own), share(entry, own)

    def ahead(k):  # the numbered pieces from G[k] on, to the next title or new count
        out, m = [], None
        for g in G[k:]:
            if kind(g) in ('running', 'gap') or not g['paras']:
                continue
            if (
                kind(g) not in ('note', 'unsure')
                or m is not None
                and g['n'] is not None
                and g['n'] < m
                or len(out) == LIST_LOOK
            ):
                break
            out.append(g)
            m = g['n'] if g['n'] is not None else m
        return out

    def other(k):  # the list from G[k] on is of another kind than the notes
        gs = ahead(k)
        if len(gs) < LIST_MIN or len(own) < NOTES_MIN:
            return None
        if cite_ >= 0.8 and not any(map(cites, gs)):
            return 'unlike'
        return 'entries' if entry_ <= 0.2 and entry(gs[0]) and share(entry, gs) >= 0.8 else None

    def like(k):
        gs = ahead(k)
        return len(own) >= NOTES_MIN and cite_ >= 0.3 and alike(gs) and share(cites, gs) >= 0.5 * cite_

    n, under, end, stop, marks, doubt = None, None, first, None, [], False
    for k in range(first, len(G)):
        g, q = G[k], kind(G[k])
        if q in ('running', 'gap') or not g['paras']:
            continue
        t, p = text(g), g['page']
        if q in ('head', 'heading'):
            if ends_(t, p) and not (p <= last and more_named(k)):
                stop = k, 'back_matter'
                break
            if p > last and not named(t):
                if p not in noted:
                    stop = k, 'heading'
                    break
                doubt = True
            if under is None:
                under = k
            continue
        if q == 'text':
            if ends_(t, p) and not (p <= last and more_named(k)):
                stop = k, 'back_matter'
                break
            if p <= last or under is not None and sum(len(x) for x in g['paras']) <= INTRO_MAX:
                continue  # what a chapter's notes open with
            stop = k, 'text'
            break
        again = n is not None and g['n'] is not None and g['n'] <= n and not g.get('letter') and g['n'] != n + 1
        if p > last and doubt and not like(k):
            stop = under, 'heading'
            break
        if p > last and again and under is None and not (p in noted and like(k)):
            stop = k, 'restart'
            break
        if p > last and read[g['paras'][-1][-1]]['pg'] - p > NOTE_PAGES:
            stop = k, 'text'
            break  # no note runs on for pages: a list that opens with a number does
        if p in odd:
            stop = k, 'layout'
            break
        if p > max(last, read[G[end]['paras'][-1][-1]]['pg']) + TAIL_NEXT:
            stop = k, 'apart'
            break
        if again and under is not None and p > last:
            marks.append((under, end))  # a chapter's end past the named pages
        last_ = G[end]['paras'][
            -1
        ]  # an untagged title the note before took in: a line of its own, set as no note's line is
        if (
            n is not None
            and not again
            and p > last
            and len(last_) + sum(map(len, G[end]['paras'][:-1])) > 1
            and _title_line(read, txt, last_, marg)
        ):
            stop = (end, last_[-1]), 'heading'
            break
        if p > last and (why := other(k)):
            stop = k if under is None else under, why
            break
        n, end, under, doubt = g['n'] if g['n'] is not None else n, k, None, False
    if stop is None and r['not_read']:
        stop = 'end', 'back_matter'
    inner = (
        _rest_line(read, txt, G[end], ends_) if G[end]['page'] > last else None
    )  # no number shows where the last note ends: what it took in after a gap
    if inner and not (stop and isinstance(stop[0], tuple) and stop[0][1] <= inner[0]):
        under, stop = None, ((end, inner[0]), inner[1])

    def line(k):
        return r['not_read'][0] if k == 'end' else l0(G[k]) if isinstance(k, int) else read[k[1]]

    def at(k):
        return tuple(line(k)[x] for x in ('pg', 'col', 'top'))

    def count(k):
        return sum(1 for g in G[first : k + 1] if kind(g) in ('note', 'unsure') and g['page'] > last)

    begins = (
        under if stop is None or under is not None else stop[0]
    )  # a heading with nothing of the notes under it ends them too

    def one(k, b):
        ii = [i for q in G[k]['paras'] for i in q]
        ii = ii[: ii.index(b[1])] if isinstance(b, tuple) and b[0] == k else ii  # the lines it keeps
        p = min(read[ii[-1]]['pg'], last if G[k]['page'] <= last else math.inf)
        b = at(b) if b is not None else None  # the page the last of them stands on
        return {'page': p, 'cut': b if b and b[0] == p else None, 'notes': count(k)}

    ends = [one(end, begins)] + [one(e, u) for u, e in reversed(marks)]
    return {
        'ends': ends,
        'stop': {
            'page': at(stop[0])[0],
            'why': stop[1],
            'text': (
                r['ended_by'] if stop[0] == 'end' else text(G[stop[0]]) if isinstance(stop[0], int) else txt[stop[0][1]]
            )[:60],
        }
        if stop
        else None,
    }


def _rest_line(read, txt, g, ends_):
    """(line, why) from which on the last note g holds what follows the notes, or None: a line that stands apart from a line that ends a
    sentence, or opens the next page after one (read_notes() then tells what of that page is the note's). A note's own paragraphs are set
    without such a gap."""
    ii = [i for p in g['paras'] for i in p]
    for a, b in zip(ii, ii[1:]):
        A, B = read[a], read[b]
        if CLOSED.search(txt[a]) and (A['pg'] != B['pg'] or B['top'] - A['top'] >= 1.8 * (A['bottom'] - A['top'])):
            return b, 'back_matter' if ends_(txt[b], B['pg']) else 'text'
    return None


def _title_line(read, txt, ii, marg):
    """Is the last of the note's lines ii a title with no heading tag? It is short, ends no sentence, opens with a capital after a
    line that ends one, and stands apart."""
    if len(ii) < 2:
        return False
    a, b = ii[-2], ii[-1]
    t = txt[b]
    A, B = read[a], read[b]
    return (
        len(t) <= 60
        and t[:1].isupper()
        and not re.search(r'[.!?,;:)\]\d"”’]\s*$', t)
        and bool(CLOSED.search(txt[a]))
        and (B['pg'] != A['pg'] or B['top'] - A['top'] >= 1.35 * (A['bottom'] - A['top']))
        and len(t.split()) <= 8
    )


def spare(n, chapter=False):
    """How many of n notes may be left as they were before the section is refused: in a chapter's own five or more, one; in
    twelve or more, two, which is what one number missing from the text counts for (its note, and the one that holds it)."""
    return max(2 if n >= 12 else 1, UNREAD_MAX * n) if chapter and n >= NOTES_MIN else UNREAD_MAX * n


def _maybe(t):
    """Does line t open with a short mark that may be a note's number, misread ("II.", "ll)", "47.")? Not an abbreviation, a
    letter before a figure ("c. 1920") or a person's initial ("J. Smith")."""
    m = MAYBE.match(t)
    if not m or m.group(1).lower() in NOT_NUMBERS or not re.search(r'[^\W_]|[|!]', m.group(1)):
        return False
    return m.group(1).isdigit() or not (
        m.group(2).isdigit() or len(m.group(1)) == 1 and m.group(1).isupper() and m.group(2).isupper()
    )


def _ended(txt, lines, right, marg, p, usual):
    """Does a paragraph end on line p? Where the numbers stand apart from the turnovers a sentence's end is enough; where they
    don't, any line may open there, so the line must end a sentence for certain or stop short."""
    if not SENTENCE_END.search(txt[p]):
        return False
    k = (lines[p]['pg'], lines[p]['col'])
    return (
        bool(usual is not None and abs(usual) >= 3.0 or CLOSED.search(txt[p]))
        or k in right
        and lines[p]['x1'] < right[k] - 0.08 * (right[k] - marg[k])
    )


def section_head(t):
    """Is t the heading of a chapter's own notes: "NOTES", "N O T ES", "Endnotes", "Notes to Chapter 3", "Notes and References"?
    Not a table's "Note: …", a title such as "Notes on Method", nor a sentence's last word ("notes.")."""
    t = ' '.join(t.split())
    if len(t) > 60 or t[:1].islower():
        return False
    if re.sub(r'[\W\d_]', '', t).lower() in ('notes', 'endnotes', 'chapternotes'):
        return not re.search(r'\d', t)
    return bool(
        re.match(
            rf'^{_BEFORE}(?:end\s?)?notes(?:\s+(?:and|&)\s+{_WITH}|\s+(?:to|for)\s+(?:chapter|part|the\s+(?:introduction|preface|conclusion|epilogue))\b.{{0,40}})\W*$',
            t,
            re.I,
        )
    )


def chapter_level(level, t):
    """Does a heading of this level, or this title, end a chapter's notes? A subheading doesn't: they may be notes in mid-chapter."""
    return level in ('H1', 'H2') or bool(backmatter.heading_kind(t) or backmatter.end_matter(t))


def untagged_title(rows, i):
    """Do rows[i] and the next open a chapter whose title has no heading tag: its number alone at the top of a page, too low to
    be the page's own, over a title in capitals that no other page repeats as its running head?"""
    return _number_over_capitals(rows, i) and not _mid_sentence(rows, i + 2)


def _number_over_capitals(rows, i):
    r, t = rows[i], rows[i + 1] if i + 1 < len(rows) else None
    if (
        not t
        or r['level']
        or t['level']
        or not r['whole']
        or t['pg'] != r['pg']
        or not _first(rows, i)
        or not re.fullmatch(r'\d{1,2}', r['text'].strip())
    ):
        return False
    w = [c for c in t['text'] if c.isalpha()]
    return (
        r['pg'] - int(r['text']) > PAGE_OFFSET
        and len(t['text'].split()) > 1
        and len(w) >= 8
        and all(c.isupper() for c in w)
        and not any(x['text'] == t['text'] for x in rows if x is not t)
    )


def _mid_sentence(rows, i):
    """Does the text at rows[i], under a page's top lines, open with a small letter? It goes on from the page before."""
    return (
        i < len(rows) and rows[i]['pg'] == rows[i - 1]['pg'] and re.sub(r'^[\W\d_]+', '', rows[i]['text'])[:1].islower()
    )


def over_lines(label: str, lines: Iterable[str]) -> list[str]:
    """What the printed lines of one page read when two or more in a row are taken together, up to as many as the label has words: "PART" above "II" is
    "PART II". Where the label has no figures of its own, a page number beside or between the lines is left out ("PART 45" above "II")."""
    parts = [line.split() for line in lines]
    if not re.search(r'\d', label):
        parts = [[word for word in words if not re.fullmatch(r'\W*\d{1,4}\W*', word)] for words in parts]
    texts = [' '.join(words) for words in parts if words]
    most = len(label.split())
    return [' '.join(texts[i : i + n]) for n in range(2, most + 1) for i in range(len(texts) - n + 1)]


def _repeated(rows, r):
    """Does r's line stand on another page too, a page number beside it or not, in capitals or not? A running head, then, and no chapter's title. A
    chapter's label may stand there on more than one line."""
    t = r['text'].strip()
    label = CHAPTER_LABEL.match(t)
    if not label:
        t = PAGE_NO.sub('', t)  # "Chapter 2 The Garden 45"; in "Chapter 2" the number is its own
    same = re.compile(rf'(?:\d{{1,4}}\W+)?{re.escape(t)}(?:\W+\d{{1,4}})?', re.I)
    others = collections.defaultdict(list)
    for x in rows:
        if x['pg'] != r['pg']:
            others[x['pg']].append(x['text'].strip())
    return any(
        same.fullmatch(text) for lines in others.values() for text in (*lines, *(over_lines(t, lines) if label else ()))
    )


def _joined_label_ends(rows: list[dict[str, Any]], e: int) -> bool:
    """ends_chapter() for a heading that took the label above it as its start ('label'): the label is judged as if it still stood above the title, so
    a subheading that only begins with "Part 1" is none of these. It counts on a later page than the notes' heading, rows[0]'s. The title can't be a
    back-matter one: lib/labeljoin.py joins no label to those."""
    label, page = rows[e]['label'], rows[e]['pg']
    return bool(
        CHAPTER_LABEL.match(label)
        and NAMED_LABEL.match(label)
        and page > rows[0]['pg']
        and not _repeated(rows, {'pg': page, 'text': label})
    )


def ends_chapter(rows, z, e):
    """Is what chapter_end stopped at (rows z to e) a chapter's end, and not a subheading in mid-chapter? "Chapter", "Part" or
    "Appendix" above a smaller heading, or opening it, says so when no other page repeats the line. 'label' of a row, if it has one: the
    label that apply.py joined to the heading the line stands in."""
    if rows[e].get('label') and not chapter_level(rows[e]['level'], ''):
        return _joined_label_ends(rows, e)
    return (
        chapter_level(rows[e]['level'], rows[e]['text'])
        or untagged_title(rows, e)
        or any(NAMED_LABEL.match(r['text']) and not _repeated(rows, r) for r in rows[z:e])
        or bool(rows[e]['level'] and NAMED_HEAD.match(rows[e]['text']))
        and not _repeated(rows, rows[e])
    )


def _opens_with(row):
    v = number(row['text'])
    return v[0] if v and v[1] and not row['level'] else None


def chapter_end(rows, a):
    """Where the notes under the heading rows[a] end. rows: the printed lines from its page on, in order: {'pg', 'text', 'level':
    the type of the heading it stands in or '', 'whole': the line is all its tag holds}. They end at the next heading, a
    bibliography's title or the like, with a chapter's number printed above it; not at "NOTES" repeated as a running head, nor at
    a subheading, when the count goes on right below. Returns (the first row past them, the row of the heading that ends them
    or None, {the rows that repeat the heading, or are another running head}, the last number read)."""
    n, again = 0, set()

    def title(i):
        return rows[i]['whole'] and (
            section_head(rows[i]['text'])
            or backmatter.heading_kind(rows[i]['text'])
            or _first(rows, i)
            and backmatter.end_matter(rows[i]['text'])
        )

    def stops(i):
        return bool(rows[i]['level'] or title(i))

    for i in range(a + 1, len(rows)):
        r = rows[i]
        if r['pg'] > rows[a]['pg'] and _number_over_capitals(rows, i):
            nx = next((v for v in (_opens_with(x) for x in rows[i + 1 :] if x['pg'] == r['pg']) if v), None)
            if untagged_title(rows, i) and not (nx and max(1, n) < nx <= n + 1 + GAP_MAX):
                return i, i, again, n
            if rows[i + 1]['whole']:
                again.add(i + 1)  # a note or the count goes on under it: a running head below a misread page number
        if not stops(i):
            v = _opens_with(r)
            if v and n < v <= n + 1 + GAP_MAX:
                n = v
            continue
        if i - 1 in again and r['level'] and r['level'] == rows[i - 1]['level']:
            again.add(i)
            continue  # its second line
        j = i + 1
        while (
            j < len(rows)
            and r['level']
            and rows[j]['level']
            and rows[j]['pg'] == r['pg']
            and not chapter_level(rows[j]['level'], rows[j]['text'])
        ):
            j += 1
        nx = None
        while nx is None and j < len(rows) and rows[j]['pg'] <= r['pg'] + 2 and not stops(j):
            nx = _opens_with(rows[j])
            j += 1
        head = section_head(r['text']) or notes_head(r['text'])
        if nx and head and r['pg'] > rows[a]['pg'] and _first(rows, i) and max(1, n - GAP_MAX) < nx <= n + 1 + GAP_MAX:
            again.add(i)
            continue
        if nx and not head and not chapter_level(r['level'], r['text']) and n < nx <= n + 2:
            continue
        z = i
        while z - 1 > a and rows[z - 1]['pg'] == r['pg'] > rows[a]['pg'] and CHAPTER_LABEL.match(rows[z - 1]['text']):
            z -= 1
        return z, i, again, n
    return len(rows), None, again, n


def _first(rows, i):
    """Row i is the first of its page, or the second (under a page number or a running head)."""
    return i < 2 or rows[i - 2]['pg'] != rows[i]['pg']


def goes_on(rows, z, n):
    """The pages where the count goes on past the end of a chapter's notes: note n + 1 right after it, or two or more numbers in
    order, before a count from 1. Their notes were not read, and a person is told."""
    want, out, first, last = n + 1, [], None, rows[z]['pg'] if z < len(rows) else None
    for r in rows[z:]:
        if r['pg'] > last + 2:
            break
        v = _opens_with(r)
        if v is None or not number(r['text'])[2]:
            continue
        if v == 1:
            break
        if first is None:
            first = v
        if v == want:
            want += 1
            out.append(r['pg'])
            last = r['pg']
    return sorted(set(out)) if len(out) > 1 or out and first == n + 1 else []


def read_chapter(
    units: list[list[dict[str, Any]]],
    heads: dict[int, str],
    text_of: Callable[..., str],
    page: int,
    whole: Callable[[dict[str, Any]], bool] | None = None,
    repeats: Collection[int] = (),
) -> dict[str, Any] | None:
    """verify.py's reading of one chapter's notes: from the "Notes" heading on `page` to what ends them, by the printed lines
    alone. heads: {unit: the type of its heading}; whole(line): it is all its tag holds; repeats: units that are no part of the notes,
    passed over as a running head is. The result is read_notes', `of` by the units given; None when no such heading stands there."""
    lines = sorted(
        backmatter.read_lines(units, visual={c['pg'] for cs in units for c in cs if c.get('pg')}), key=lambda l: l['pg']
    )
    txt = [backmatter.norm(text_of(backmatter.line_chars(l, units))) for l in lines]

    def level(l):
        us = [heads.get(u, '') for u, _ in l['chars']]
        t = max(set(us), key=us.count)
        return t if us.count(t) * 2 > len(us) else ''

    rows = [
        {'pg': l['pg'], 'text': t, 'level': level(l), 'whole': whole is None or whole(l)} for l, t in zip(lines, txt)
    ]

    def two(i):
        return (
            i + 1 < len(rows)
            and rows[i]['level']
            and rows[i]['level'] == rows[i + 1]['level']
            and section_head(txt[i] + ' ' + txt[i + 1])
        )  # set on two lines

    a = next(
        (
            i
            for i, r in enumerate(rows)
            if r['pg'] == page and (two(i) or section_head(txt[i]) and (r['level'] or r['whole']))
        ),
        None,
    )
    if a is None:
        return None
    b = a + 1 if two(a) else a
    z, _, again, _ = chapter_end(rows, b)
    got = {uk for i in range(a, z) for uk in lines[i]['chars']}
    us, back = sorted({u for u, _ in got}), {}
    for m, u in enumerate(us):
        for q, k in enumerate(k for k in range(len(units[u])) if (u, k) in got):
            back[m, q] = u, k
    sub = [[units[u][k] for k in range(len(units[u])) if (u, k) in got] for u in us]

    def of(ii):
        on = {u for i in ii for u, _ in lines[i]['chars']}
        return {m for m, u in enumerate(us) if u in on}

    passed_over = of(again) | {m for m, u in enumerate(us) if u in repeats}
    r = read_notes(
        sub, {m for m, u in enumerate(us) if u in heads} | of((a, b)), text_of, chapter=True, repeats=passed_over
    )
    return {**r, 'of': {back[k]: v for k, v in r['of'].items()}}


def notes_head(t):
    """Is t a "Notes" heading, or a running head that says so beside its page number ("Notes to Chapter 1", "212 NOTES")?"""
    return bool(NOTES_LINE.match(PAGE_NO.sub('', t)))


def _follows(a, b):
    """Note b is the one after note a: the next number, or a letter added to a's own."""
    return b['n'] == a['n'] + 1 or b['n'] == a['n'] and bool(b.get('letter'))


def _cut(groups, zi, z, keep, rest, lines, past):
    """The last note keeps the lines `keep`; what follows becomes text of its own, the part past the last page apart."""
    ks = set(keep)
    z['paras'] = [p for p in ([i for i in p if i in ks] for p in z['paras']) if p]
    z['lines'] = len(keep)
    new = [
        {'kind': kind, 'n': None, 'page': lines[ii[0]]['pg'], 'paras': [ii], 'lines': len(ii)}
        for kind, ii in (('text', [i for i in rest if not past[i]]), ('beyond', [i for i in rest if past[i]]))
        if ii
    ]
    groups[zi + 1 : zi + 1] = new


def _numbers_inside(texts, n, follows):
    """How many other notes may be hidden in note n, wherever their numbers stand on the page: the lines that open with n + 1,
    n + 2, … ; or any count of three or more, unless note n + 1 follows (the count is then a list in the note itself).
    A guard on the reading, so that a run of notes is never taken for one."""
    vs = [v[0] for v in map(number, texts) if v and v[1] and v[2]]
    want = n + 1
    for v in vs:
        if v == want:
            want += 1
    best = run = 0
    for a, b in zip([None] + vs, vs):
        run = run + 1 if a is not None and b == a + 1 else 1
        best = max(best, run)
    return max(want - n - 1, best if best >= 3 and not follows else 0)


def _opens(lines, xs, off, i, p, cur, usual, txt):
    """Line i opens a new paragraph of the note it stands in (its numbers' lines are set in from the margin): it is set in
    and the line above isn't, or it is back on the margin after a passage set in whole."""
    if usual is None or usual < backmatter.ALIGN_INDENT[0]:
        return False  # a hanging indent: every line under the number is set in
    a, b = off(i) >= backmatter.ALIGN_INDENT[0], off(p) >= backmatter.ALIGN_INDENT[0]
    if a and not b:
        return bool(SENTENCE_END.search(txt[p]) or txt[p].endswith(':'))
    if not a and b:
        last = cur['paras'][-1]
        return len(last) >= 2 and all(off(k) >= backmatter.ALIGN_INDENT[0] for k in last)
    return False
