"""contents.py: a contents page read from its printed lines, one entry at a time (#227). Reads only: apply.py's fix_contents()
decides which tags may be taken apart and writes TOC and TOCI; verify.py reads the pages again and compares.

An auto-tagger makes lists or many-line paragraphs of a contents page, so tags cut across entries. The printed lines don't: an
entry ends (or, on some pages, starts) with its page number. The rules are about the shape of the page. The one use of its words is to
refuse a page whose own heading names an index, a bibliography or notes. A page that doesn't read clearly is refused whole, with
the reason, for a person. A list of names with rising amounts has the shape of a contents page and can't be told from one here:
the step only reads pages the work order names as contents, and a page between two of those."""

import collections, re, unicodedata
from lib import backmatter, structrows

ENTRIES_MIN = 3  # a contents page has at least this many entries with a page number (a page after a built one: 2)
NUMBERED_MIN = 0.5  # ... and at least this share of its items has one (a page of topics without numbers is refused)
UNREAD_MAX = 0.4  # more than this share of the page numbers not readable: refused
FALLS = (1, 0.15)  # page numbers going back: at most 1, else this share (a list of figures starts again)
ITEM_LINES = 6  # an item over more lines than this isn't a title: prose, or a layout read wrongly
LINES_EACH = 3  # more printed lines than this for each item, over the whole page: prose with some numbers at line ends
LIKE_MIN = 0.6  # this share of the entries written as index entries, citations or notes: refused as that
JOIN_MIN, JOIN_SHARE = (
    5,
    0.8,
)  # headings that each stand above one entry (a country above its author): joined when a page has this many
PAGES_MAX = 25  # as op_toc's guard: more pages than this is no table of contents
MIXED = 3  # so many letters at another height in a line printed close over another: the two are still mixed, refused
NEAR = 0.85  # the white space above a line joined to the entry over it, in parts of the space below: past this a person compares it
LETTERS = {
    'Lu',
    'Ll',
    'Lt',
    'Lo',
    'Nd',
}  # letters and digits, by their Unicode category: an accent on its own is not one
ROMAN = re.compile(r'^m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$', re.I)
LABEL = re.compile(
    r'^(?:(?:chapter|part|section|appendix|lesson|unit|book|volume|tour|table|figure|chart|map|plate)\b|(?:\d{1,3}|[ivxl]{1,6}|[a-z])\s?[.):]\s?\S|\d{1,2}\s+[^\W\d_])',
    re.I,
)
NUMBERED = re.compile(r'^\d{1,2}[.–-]\d{1,3}\s|^(?:\d{1,3}|[ivxl]{1,6}|[a-z])\s?[.):]\s?\S|^\d{1,2}\s+[^\W\d_]', re.I)
WORD_NO = re.compile(
    r'^(?:'
    + '|'.join(r'\s?'.join(w) for w in ('chapter', 'appendix', 'lesson', 'unit'))
    + r')\s+(?:\d{1,2}|[ivxl]{1,6}|[a-z])\b[.:]?\s+\S',
    re.I,
)  # "CHAPTER 3 The Tides", its word also printed wide
INITIALS = re.compile(r'^(?:[A-Z]\.\s?){1,3}[A-Z][a-z]')
TWO_INITIALS = re.compile(r'^(?:[A-Z]\.\s?){2,3}[A-Z][a-z]')  # "A. B. Marsh"; "B. History" is a group's own label
PART_NO = re.compile(
    r'^(?:PART|BOOK|SECTION|CHAPTER|UNIT|VOLUME)\s+(\w{1,4})[.:]?\s+(?=\S)'
)  # "PART n THE OUTER ISLANDS": its number may be misread
PART_LINE = re.compile(
    r'^(?:part|book|section|unit)\s+(?:\d{1,2}|[ivxl]{1,6}|one|two|three|four|five|six|seven|eight|nine|ten)\b', re.I
)
OWN_NO = re.compile(r'^\d{1,3}[.:]?\s')  # a title with a number of its own: "12. …"
LETTER = re.compile(r'^[A-Z]\.')
LEADERS = re.compile(r'(?:[.·•…_]\s?){3,}')
CITES = re.compile(r'\b(?:follow(?:s|ing)?|facing|after|see|on)\s+(?:pages?|pp?\.)\s+\d+\W*$', re.I)
RUNHEAD = re.compile(r'^(?:([ivxl]{1,6})\s+[^\W\d_].*|.*[^\W\d_]\s+([ivxl]{1,6}))$', re.I)
BARHEAD = re.compile(r'^(?:([ivxl]{1,6})\s*[|•·]\s*[^\W\d_].*|.*[^\W\d_]\s*[|•·]\s*([ivxl]{1,6}))$', re.I)
LABEL_ONLY = re.compile(
    r'^(?:chapter|part|section|appendix|lesson|unit|book|volume)\s?(?:\d{1,2}|[ivxl]{1,6}|[a-z]|one|two|three|four|five|six|seven|eight|nine|ten)?[.:]?$',
    re.I,
)
COLHEAD = re.compile(r'^(?:chapter|page|chapter\s+page|page\s+chapter)$', re.I)
HEAD = re.compile(r'^\W*(?:[\divxl]{1,6}\W+)?(?:table\s?of\s?)?contents(?:\W+[\divxl]{1,6})?\W*$', re.I)
OPEN_END = re.compile(
    r'(?:[,:;&–—-]|\b(?:a|an|the|and|or|of|to|in|on|for|by|from|with|as|at|into|its|their|your|our|his|her|new|towards?|among|between|under|over|through|during|after|before|against|versus|vs\.?))$',
    re.I,
)
UNREAD = re.compile(r'^[\dIilOoSsZzBbHUAÇÎÏîïxXvV$¿§\]\[|.,\'-]{1,6}$')
ROMANISH = re.compile(
    r'^(?=.*[ivxlIVXL])[ivxlcIVXLCÎÏîïHU1]{2,7}$'
)  # "XXÎii", "xiH": a roman page number misread in the scan's text
WORDS = {'ill', 'civil', 'lili'}
COMMA_PAGE = re.compile(
    r"[^\W\d_][)\]’”\"']?(?:,\s?\d{1,4}(?:\s?[-–]\s?\d{1,4})?)+\W*$"
)  # "harbor, 31", "harbor, 31, 40–42"
CITED = re.compile(
    r'[:,]\s?\d{1,4}\s?[-–]\s?\d{1,4}\W*$|^[^\W\d_][\w’\'-]+, [^\W\d_].*\b(?:1[5-9]|20)\d\d\b.*[:,]\s?\d{1,4}\W*$'
)  # "…: 3-30", "Smith, J. … 1950, 12"
SOURCES = re.compile(
    r'^(?:(?:selected\s+)?bibliography\s+(?:and\s+)?sources|sources\s+consulted)$', re.I
)  # headings only a contents page is checked for
NOTES_ON = re.compile(r'^notes\s+on\s+the\s+text$', re.I)
NOTE_LIKE = re.compile(r'^\d{1,3}\s?[.)]?\s.*\d\.$')  # "12. Title, 45."

# why a page kept its tags, as review.md says it: read_page()'s reasons first, then those of apply.py's fix_contents()
SAID = {
    'no_lines': 'no printed line could be read on it',
    'lines_mixed': 'two of its printed lines overlap and could not be told apart',
    'side_by_side': 'its entries stand in columns or side by side',
    'few_entries': 'too few of its lines end or start with a page number',
    'few_numbered': 'too few of its lines end or start with a page number',
    'numbers_unreadable': 'too many of its page numbers could not be read',
    'numbers_out_of_order': 'its page numbers go back too often',
    'item_too_long': 'an entry is too long to be a title',
    'reads_as_prose': 'it reads as running text',
    'reads_as_index': 'it reads as an index',
    'reads_as_bibliography': 'it reads as a bibliography',
    'reads_as_notes': 'it reads as notes',
    'own_heading': 'its own heading names another section',
    'index_start': 'it is in the index',
    'notes_pages': 'it is one of the notes pages',
    'too_many_pages': 'too many pages are named as contents',
    'spoken_text': 'a tag there has spoken text or alt text',
    'holds_other_tags': 'its tags hold a table, a figure or another tag that must stay whole',
    'nothing_read': 'part of it has no characters that could be read',
    'run_across_entries': 'one piece of its text holds parts of several entries',
    'mixed_languages': 'an entry is in two languages, or its languages take turns',
    'form_content': 'its text is drawn in a way that could not be moved safely',
    'named_elsewhere': 'a bookmark or a link points at one of its tags',
    'not_carrying_on': 'its page numbers do not carry on from the page before to the page after',
    'shared_tag': 'one of its tags also holds text of a page that was not built',
}


def other_kind(text, page):
    """'index', 'bib' or 'notes' when a line names that section as the page's own heading or running head, else None. A number larger
    than the page's own place in the PDF is a contents entry's ("Notes 245" on PDF 9), so the line is an entry, not a heading."""
    ns = [n for t in (text.split() or [''])[:: max(1, len(text.split()) - 1)] if (n := _number(t, 9999))]
    if any(k == 1 and n > page for k, n in ns):
        return None
    t = structrows.strip_num(text)
    if NOTES_ON.match(t):
        return (
            None if any(n > page for _, n in ns) else 'notes'
        )  # also a front matter section: "Notes on the Text xi" on PDF 9 is an entry
    return next((k for k in ('notes', 'index', 'bib') if structrows.SECT[k].match(t)), None) or (
        'bib' if SOURCES.match(t) else backmatter.heading_kind(t)
    )


def roman(s):
    if not s or not ROMAN.match(s):
        return None
    v = [dict(i=1, v=5, x=10, l=50, c=100, d=500, m=1000)[c] for c in s.lower()]
    return sum(-a if i + 1 < len(v) and a < v[i + 1] else a for i, a in enumerate(v))


def carries_on(numbers, before, after):
    """A page between two contents pages goes on with them: its page numbers start at or after the last one of the page before and
    stop at or before the first one of the page after. False when one of the three has none (it can't be told)."""
    return bool(numbers and before and after) and before[-1] <= min(numbers) and max(numbers) <= after[0]


def _number(tok, top):
    t = tok.strip('.,;/|•·…—–-[]() ')
    if re.fullmatch(r'\d{1,4}', t) and 0 < int(t) <= top:
        return (1, int(t))
    if re.fullmatch(r'\d{1,4}[-–]\d{1,4}', t):
        return _number(re.split('[-–]', t)[0], top)
    if re.fullmatch(r'[ivxlc]{1,7}|[IVXLC]{1,7}', t) and t not in ('l', 'L', 'c', 'C') and roman(t) and roman(t) <= 60:
        return (0, roman(t))
    return None


def _level(a, b):
    """Two characters (left, right, top, bottom, its category when it is a letter or digit) printed at one height: less than a quarter of a line's height apart, as in a line
    scanned at a slant, or a letter drawn twice for bold. Lines printed close over each other stand further apart than that."""
    h = 0.25 * min(a[3] - a[2], b[3] - b[2])
    return abs(a[2] - b[2]) <= h and abs(a[3] - b[3]) <= h


def _over_each_other(a, b):
    return (
        a[4] and b[4] and min(a[1], b[1]) - max(a[0], b[0]) > 0.5 * min(a[1] - a[0], b[1] - b[0]) and not _level(a, b)
    )


def _printed_over(l, q):
    """Two printed lines whose heights overlap in the scan's text: their letters stand over each other, at the same place across the
    page. Pieces of one line stand beside each other. An accent drawn on its own above its letter is no line."""
    return sum(any(_over_each_other(a, b) for a in l['at']) for b in q['at']) >= max(1, 0.3 * len(q['at']))


def _give_back(l, q):
    """The last characters of l that stand at q's height and not at l's own begin the new line q: they were read into l because nothing
    of it stood over them yet."""
    n = len(l['at'])
    while n > 1 and _level(l['at'][n - 1], q['at'][0]) and not _level(l['at'][n - 1], l['at'][0]):
        n -= 1
    q['at'], q['chars'], l['at'], l['chars'] = (
        l['at'][n:] + q['at'],
        l['chars'][n:] + q['chars'],
        l['at'][:n],
        l['chars'][:n],
    )
    for m in (l, q):
        m['x'], m['x1'], m['top'], m['bottom'] = (f(a[k] for a in m['at']) for k, f in enumerate((min, max, min, max)))


def _mixed(l):
    """One of two lines printed over each other that still holds words of the other: from left to right its letters change height."""
    runs = []
    for a in sorted(a for a in l['at'] if a[4] not in ('', 'Nd')) if l.get('close') else ():
        if runs and _level(runs[-1][-1], a):
            runs[-1].append(a)
        else:
            runs.append([a])
    return sum(len(r) >= MIXED for r in runs) > 1


def rows(units):
    """The printed lines, top to bottom, each joined across the page: a page number belongs to the title at its height, however
    wide the space between them. Pieces are put together in content order first, so a page scanned at a slant holds. Two lines
    printed so close that their heights overlap stay two: each piece goes with the one at its own height (#227, 224b M-1)."""
    bits, open_ = [], {}

    def over(a, b, share=0.5):
        return min(a['bottom'], b['bottom']) - max(a['top'], b['top']) >= share * min(
            a['bottom'] - a['top'], b['bottom'] - b['top']
        )

    for u, cs in enumerate(units):
        for k, c in enumerate(cs):
            if not str(c.get('text') or '').strip() or c.get('pg') is None:
                continue
            q = {
                'pg': c['pg'],
                'x': float(c['x0']),
                'x1': float(c.get('x1', float(c['x0']) + 1)),
                'top': float(c['top']),
                'bottom': max(float(c['bottom']), float(c['top']) + 1),
                'chars': [(u, k)],
            }
            letter = unicodedata.category(str(c['text']).strip()[0])
            letter = letter if letter in LETTERS else ''
            q['at'] = [(q['x'], q['x1'], q['top'], q['bottom'], letter)]
            L = open_.setdefault(c['pg'], [])
            near = [l for l in reversed(L[-4:]) if over(l, q)]
            ln = near[0] if near else None
            if ln and (
                ln.get('close') or letter and _printed_over(ln, q)
            ):  # two lines over each other: the one at its own height
                end = lambda l: next((a for a in reversed(l['at']) if a[4]), l['at'][-1])  # its last letter
                ln = min(
                    (l for l in near if not (letter and _printed_over(l, q))),
                    key=lambda l: abs(end(l)[3] - q['bottom']),
                    default=None,
                )
                if ln and letter and len(near) > 1 and not _level(end(ln), q['at'][0]):
                    ln = None
                for l in (q, *near):
                    l['close'] = True
                if ln is None:
                    _give_back(near[0], q)
            if ln is None:
                L.append(q)
                bits.append(q)
            else:
                _join(ln, q)
    out = []
    for b in sorted(bits, key=lambda l: (l['pg'], (l['top'] + l['bottom']) / 2)):
        ln = next(
            (
                l
                for l in reversed(out[-3:])
                if l['pg'] == b['pg']
                and over(l, b)
                and not _printed_over(l, b)
                and not (l.get('close') and b.get('close') and not _level(l['at'][0], b['at'][0]))
            ),
            None,
        )
        if ln is None:
            out.append(b)
        else:
            _join(ln, b)
    out = sorted(out, key=lambda l: (l['pg'], (l['top'] + l['bottom']) / 2))

    def lone(l):
        t = ''.join(str(units[u][k]['text']) for u, k in l['chars'])
        return t.isdigit() and len(t) <= 4

    n = 0
    while (
        n < len(out) - 1
    ):  # a page number printed some points higher or lower than its title; the title's own height stays the line's
        (t, no) = (out[n + 1], out[n]) if lone(out[n]) else (out[n], out[n + 1])
        y = t['top'], t['bottom']
        if (
            t['pg'] == no['pg']
            and lone(no)
            and not lone(t)
            and no['x'] > t['x1'] + min(t['bottom'] - t['top'], no['bottom'] - no['top'])
            and over(t, no, 0.3)
        ):
            _join(t, no)
            t['top'], t['bottom'] = y
            out[n : n + 2] = [t]
        n += 1
    return out


def _join(a, b):
    a['chars'] = a['chars'] + b['chars']
    a['at'] = a['at'] + b['at']
    if b.get('close'):
        a['close'] = True
    for k, f in (('x', min), ('top', min), ('x1', max), ('bottom', max)):
        a[k] = f(a[k], b[k])


def _measure(l, units, gt, top):
    cs = backmatter.line_chars(l, units)
    txt = ' '.join(gt(cs).split())
    vis = sorted((c for c in cs if str(c.get('text') or '').strip()), key=lambda c: float(c['x0']))
    bare = LEADERS.sub(' ', txt)
    toks = bare.split()
    h = max(l['bottom'] - l['top'], 1.0)

    def edge(n, last):  # the space beside the last (first) n characters
        if n >= len(vis):
            return 0.0
        a, b = (vis[-n - 1], vis[-n]) if last else (vis[n - 1], vis[n])
        return float(b['x0']) - float(a.get('x1', a['x0']))

    x = {'text': txt, 'toks': toks, 'h': h, 'end': None, 'end_all': None, 'start': None, 'gap': 0.0, 'unread': False}
    x['label'], x['label_only'] = bool(LABEL.match(txt)), bool(LABEL_ONLY.match(bare.strip()))
    m = PART_NO.match(txt)
    own = txt[m.end() :] if m and not OPEN_END.search(m[1]) else txt  # a part's title is judged without its number
    if sum(c.isalpha() for c in own) < 4:
        own = txt
    x['caps'] = own == own.upper() and sum(c.isalpha() for c in own) >= 4
    x['starts'] = [
        (float(c['x0']), str(c['text']).strip()) for c in vis[:20]
    ]  # where a title starts after its number (contentsheads.py)
    if not toks:
        return x
    if x['label_only'] and len(toks) == 2 and _number(toks[1], top) and edge(len(toks[1]), True) >= 1.2 * h:
        x['label_only'] = False
    if len(toks) > 1 and not x['label_only'] and not CITES.search(txt):
        x['end'] = _number(toks[-1], top)
        x['gap'] = edge(len(toks[-1]), True)
        d = [t for t in toks[-3:]]
        while d and not d[0].isdigit():
            d = d[1:]
        if len(d) > 1 and all(t.isdigit() for t in d) and len(d) < len(toks):
            x['end_all'] = [n for i in range(len(d) - 1) if (n := _number(''.join(d[i:]), top))]
        if (
            x['end'] is None
            and UNREAD.match(toks[-1])
            and (re.search(r'\d', toks[-1]) or not re.search(r'[a-z]{2}', toks[-1]))
        ):
            x['unread'] = True
        if x['end'] is None and ROMANISH.match(toks[-1]) and toks[-1].lower() not in WORDS:
            x['unread'] = True
        x['start'] = _number(toks[0], top)
        if x['start'] and toks[0].isdigit() and toks[1].isdigit():
            x['start_all'] = _number(toks[0] + toks[1], top)
    # where a wrapped title could have gone on: the line's end without its page number and leaders
    n = len(vis)
    if x['end'] or x['unread']:
        n -= len(toks[-1])
        while n > 1 and not vis[n - 1]['text'].isalnum():
            n -= 1
    x['tx1'] = float(vis[max(n, 1) - 1].get('x1', 0))
    fw = len(toks[0])
    x['first_w'] = float(vis[min(fw, len(vis)) - 1].get('x1', 0)) - float(vis[0]['x0'])
    return x


def _rising(vals):
    best = []
    for i, v in enumerate(vals):
        best.append(1 + max((best[j] for j in range(i) if vals[j] <= v), default=0))
    return max(best, default=0)


def _join_heads(out):
    """A country above each author, a date above each title: when at least JOIN_MIN headings of the page stand above exactly one
    entry, and they are at least JOIN_SHARE of its headings, each of them is the first line of the entry below it. A title that opens
    with a number of its own starts there, so a line above it may be the author of the title before: it joins only when it clearly stands
    nearer to the title below, else it stays loose and review.md lists it."""
    flat = [(s, n) for s, its in enumerate(out) for n, i in enumerate(its) if i['kind'] != 'keep']
    kinds = [out[s][n]['kind'] for s, n in flat]
    heads = [k for k, t in enumerate(kinds) if t == 'heading']
    one = [k for k in heads if kinds[k + 1 : k + 2] == ['entry'] and kinds[k + 2 : k + 3] != ['entry']]
    if len(one) < JOIN_MIN or len(one) < JOIN_SHARE * len(heads):
        return

    def off(k):  # not clearly nearer to the entry below than to what stands above
        p, h, e = (out[s][n] for s, n in flat[k - 1 : k + 2]) if k else (None,) * 3
        return (
            bool(p) and p['page'] == h['page'] == e['page'] and e['top'] - h['bottom'] > 0.75 * (h['top'] - p['bottom'])
        )

    own = lambda k: NUMBERED.match(out[flat[k][0]][flat[k][1]]['text'])
    doubt = {k for k in one if off(k)}
    if not any(own(k + 1) and not own(k) for k in doubt):
        doubt = set()
    for k in reversed(one):
        (s, a), (z, b) = flat[k], flat[k + 1]
        if s != z or b != a + 1 or k in doubt:
            continue
        h, e = out[s][a], out[s][b]
        parts = {u: set(cs) for u, cs in h['parts'].items()}
        for u, cs in e['parts'].items():
            parts[u] = parts.get(u, set()) | cs
        out[s][a : b + 1] = [
            {
                **e,
                'lines': h['lines'] + e['lines'],
                'text': h['text'] + ' ' + e['text'],
                'starts': h['starts'],
                'parts': parts,
                'first': min(h['first'], e['first']),
                'order': h['order'] + [u for u in e['order'] if u not in h['order']],
                'joined': True,
            }
        ]


def _reads_as(num, flat, body):
    """Why the entries are no contents entries although they end in page numbers that rise, or None: written as an index ("harbor,
    31", with no label of their own), as citations or as notes, or prose in which some lines end in a number."""
    share = lambda rx: sum(bool(rx.search(i['text'])) for i in num) / len(num)
    if share(CITED) >= LIKE_MIN:
        return 'reads_as_bibliography'
    if share(NOTE_LIKE) >= LIKE_MIN:
        return 'reads_as_notes'
    if share(COMMA_PAGE) >= LIKE_MIN and share(LABEL) < 0.3:
        return 'reads_as_index'
    if len(body) > LINES_EACH * len(flat):
        return 'reads_as_prose'
    return None


def read_page(segments, npages, gt, after=False, heads=(), page=None, under=()):
    """segments: [units]: the content of each part of one contents page between its headings, each unit the characters of one
    kid. after: the page before was built; under: its 'under'. heads: [(text, number of segments before it)] of the page's heading tags; page: its place
    in the PDF. {'why': reason, …} or {'segments': [[item]], 'layout', 'entries', 'items', 'unread', 'lines', 'numbers': its page numbers in order,
    'under': [(height, how far set in)] of the names under its titles};
    an item: {'kind': 'entry' | 'heading' | 'keep', 'lines', 'text', 'parts': {unit: set of characters}, 'number', 'unread', 'order'}."""
    top = int(1.2 * npages) + 30
    segs = []
    for s, units in enumerate(segments):
        segs.append([{**l, 'col': 0, **_measure(l, units, gt, top)} for l in rows(units)])
    every = [l for ls in segs for l in ls if l['toks']]
    if not every:
        return {'why': 'no_lines'}
    if any(_mixed(l) for l in every):
        return {'why': 'lines_mixed', 'lines': len(every)}
    if page is not None:
        lead = next(
            (l['text'] for l in every if sum(c.isalpha() for c in l['text']) >= 3), ''
        )  # its first printed line with words
        own = next(
            (
                k
                for t, n in [(lead, 0), *heads]
                if (n == 0 or n < len(segs) and not re.search(r'\d', t)) and (k := other_kind(t, page))
            ),
            None,
        )
        if own:
            return {'why': 'own_heading', 'kind': own}
    tops, bots = {}, {}
    for l in every:
        tops[l['pg']] = min(tops.get(l['pg'], 1e9), l['top'])
        bots[l['pg']] = max(bots.get(l['pg'], 0), l['bottom'])
    for l in every:  # a page number alone or a "viii Contents" at the page's edge: stays as it is
        at_edge = l['top'] <= tops[l['pg']] + 2 * l['h'] or l['bottom'] >= bots[l['pg']] - 2 * l['h']
        only = re.sub(r'\W', '', l['text'])
        l['keep'] = (
            bool(COLHEAD.match(l['text']))
            or at_edge
            and (
                bool(HEAD.match(l['text']))
                or len(only) <= 5
                and (
                    _number(only, 9999) is not None
                    or only.lower() in ('vili', 'vlll', 'vix', 'viil')
                    or len(only) <= 3
                    and len(l['toks']) == 1
                    and l['bottom'] >= bots[l['pg']] - 1
                )
            )
        )
        m = at_edge and BARHEAD.match(l['text'])
        n = m and roman(m[1] or m[2])  # "xiv | Tables" at the top or bottom
        if n and 0 <= l['pg'] - n <= 12:
            l['keep'] = True
        if after and l['top'] <= tops[l['pg']] + 1 and not l['keep']:  # "xii Tables" at the top of a page that goes on
            m = RUNHEAD.match(l['text'])
            n = m and roman(m[1] or m[2])
            l['keep'] = bool(n and 0 <= l['pg'] - n <= 12 and not (m[1] and l['end'])) or len(l['text']) <= 3
    body = [l for l in every if not l['keep']]
    if not body:
        return {'why': 'no_lines'}
    # which side carries the page numbers
    ends = [l for l in body if l['end']]
    starts = [l for l in body if l['start'] and len(l['toks']) > 1]
    # the line of right-hand page numbers, a column at a time
    right, strict = {}, {}
    for k in {(l['pg'], l['col']) for l in ends}:
        xs = [l['x1'] for l in ends if (l['pg'], l['col']) == k]
        m, n = max(((x, sum(abs(x - y) <= 5 for y in xs)) for x in xs), key=lambda z: z[1])
        if n >= 0.6 * len(xs) and n >= 3:
            right[k] = m
            strict[k] = n >= 0.85 * len(xs)
    for l in body:
        r = right.get((l['pg'], l['col']))
        l['aligned'] = r is not None and abs(l['x1'] - r) <= 6
        if (
            l['end'] is None
            and l['aligned']
            and l['gap'] >= 1.2 * l['h']
            and len(l['toks']) > 1
            and len(l['toks'][-1]) <= 5
        ):
            l['unread'] = True
        if (
            l['end']
            and l['end'][0] == 0
            and len(l['toks'][-1]) == 1
            and not l['aligned']
            and (r is not None or l['label'] and len(l['toks']) == 2)
        ):
            l['end'] = None  # "World War I"
        if l['unread'] and strict.get((l['pg'], l['col'])) and not l['aligned']:
            l['unread'] = False  # numbers stand in a line at the right: this one doesn't
    last = [l for l in body if l['end'] or l['unread']]
    for a, b in zip(starts, starts[1:]):  # "2 53 Notes" after page 243 is 253
        if b['start'] < a['start'] and b.get('start_all') and b['start_all'] >= a['start']:
            b['start'] = b['start_all']
    vs = [l['start'] for l in starts]
    steps = [b[1] - a[1] for a, b in zip(vs, vs[1:]) if a[0] == b[0] == 1]
    first = (
        len(starts) >= max(ENTRIES_MIN, 1.5 * len(last))
        and _rising(vs) >= 0.85 * len(vs)
        and steps
        and (
            sum(s == 1 for s in steps) < 0.6 * len(steps)
            or not last
            and sum(s != 1 for s in steps) >= max(3, 0.2 * len(steps))
        )
    )  # one-page poems rise by 1 too, but not a whole page of them
    if first:
        for l in body:
            l['num'], l['unread'] = l['start'], False
    else:
        prev = None
        for l in body:  # "1 03" is 103 when 3 would go back
            l['num'] = l['end']
            if l['end'] and prev and l['end'] < prev and l['end_all']:
                l['num'] = next((v for v in l['end_all'] if v >= prev), l['end'])
            if l['num'] and (
                prev is None or prev < l['num'] and (l['num'][0] > prev[0] or l['num'][1] < prev[1] + npages / 2)
            ):
                prev = l['num']
    # printed side by side: words on both sides of a wide space in several lines, or many lines that start in the right half
    beside = sum(_wide(l, units) for ls, units in zip(segs, segments) for l in ls if l['toks'] and not l['keep'])
    x0, x1 = min(l['x'] for l in body), max(l['x1'] for l in body)
    far = [
        l['x']
        for l in body
        if l['x'] > x0 + 0.42 * (x1 - x0) and sum(c.isalpha() for c in l['text']) >= 6 and not l['aligned']
    ]
    if beside >= max(2, 0.12 * len(body)) or max((sum(abs(a - b) <= 3 for b in far) for a in far), default=0) >= 4:
        return {'why': 'side_by_side', 'lines': len(body)}
    names = [tuple(x) for x in under]
    out = [_items(ls, first, body, right, names) for ls in segs]
    for its, units in zip(out, segments):
        for i in its:
            i['order'] = _order(i.pop('ls'), units, first)
    _join_heads(out)
    flat = [i for its in out for i in its if i['kind'] != 'keep']
    num = [i for i in flat if i['number'] or i['unread']]
    good = [i['number'] for i in flat if i['number']]
    info = {
        'layout': 'number_first' if first else 'number_last',
        'entries': len(num),
        'items': len(flat),
        'unread': len(num) - len(good),
        'lines': len(body),
    }
    if len(num) < (2 if after else ENTRIES_MIN):
        return {'why': 'few_entries', **info}
    if len(num) < NUMBERED_MIN * len(flat):
        return {'why': 'few_numbered', **info}
    if len(num) - len(good) > UNREAD_MAX * len(num):
        return {'why': 'numbers_unreadable', **info}
    falls = sum(b < a for a, b in zip(good, good[1:]))
    if falls > max(FALLS[0], FALLS[1] * len(good)):
        return {'why': 'numbers_out_of_order', 'falls': falls, **info}
    like = _reads_as(num, flat, body)
    if like:
        return {'why': like, **info}
    if max((i['lines'] for i in flat), default=0) > ITEM_LINES:
        return {'why': 'item_too_long', **info}
    return {'segments': out, 'numbers': good, 'under': names[len(under) :], **info}


def _order(ls, units, first):
    """An item's units in the order they are read: line by line, left to right, and a page number printed at the right after the
    whole title, also when the title goes on in the next line or an author's name stands under it. The number moves whole or not at
    all: in "Learning: 4" + "7" its first digit shares a piece with the title, so 47 stays where its line ends."""
    at, late = {}, set()
    for n, l in enumerate(ls):
        vis = sorted(((float(units[u][k]['x0']), u, k) for u, k in l['chars']))
        for x, u, _ in vis:
            at.setdefault(u, (n, x))
        if not first and not l['keep'] and (l['num'] or l['unread']) and l['toks']:
            size = len(l['toks'][-1])
            m, apart = _number_start(vis, units, size, l['h'])
            if m > size and not apart and not (l['num'] and m == len(str(l['num'][1]))):
                continue  # digits close before it: its own, or the title's
            tail = {(u, k) for _, u, k in vis[-m:]}
            own = {u for u, _ in tail}
            if all((u, k) in tail for u in own for k, c in enumerate(units[u]) if str(c.get('text') or '').strip()):
                late |= own
    return sorted(at, key=lambda u: (u in late, at[u]))


def _number_start(vis, units, size, h):
    """How many of a line's last characters may belong to its page number: the last word's, and digits (or roman numerals) set
    close before it, since some PDFs print "47" with a space inside; and whether a wide space sets them all apart from the title."""
    char = lambda i: units[vis[i][1]][vis[i][2]]
    space = lambda m: float(char(-m)['x0']) - float(
        char(-m - 1).get('x1', char(-m - 1)['x0'])
    )  # before the last m characters
    same = '0123456789' if str(char(-1)['text']).isdigit() else 'ivxlc'
    m = size
    while m < len(vis) and str(char(-m - 1)['text']) in same and space(m) < h:
        m += 1
    return m, m < len(vis) and space(m) >= 1.2 * h


def _wide(l, units):
    """Words on both sides of a wide space, and the left side more than a label ("Chapter 1")."""
    vis = sorted(
        (units[u][k] for u, k in l['chars'] if str(units[u][k].get('text') or '').strip()), key=lambda c: float(c['x0'])
    )
    words = lambda cs: sum(c['text'].isalpha() for c in cs)
    for n in range(1, len(vis)):
        if (
            float(vis[n]['x0']) - float(vis[n - 1].get('x1', vis[n - 1]['x0'])) < 2.5 * l['h']
            or words(vis[:n]) < 4
            or words(vis[n:]) < 4
        ):
            continue
        a, b = (''.join(c['text'] for c in q) for q in (vis[:n], vis[n:]))
        if not LABEL_ONLY.match(a) and not any(re.fullmatch(r'\W*(?:page)?[\divxlc\W]*', t, re.I) for t in (a, b)):
            return True
    return False


def _items(ls, first, body, right, names):
    """One segment's lines put into items. Page number last: an item goes on until a line that ends in one; a line without one is
    the start of a title set over more lines (_goes_on), an author's name under its title (_tail), or a heading of its own.
    names: (height, how far set in) of the names found under titles, on the page before and here; _tail adds to it."""
    col = collections.defaultdict(list)
    for l in body:
        col[l['pg'], l['col']].append(l)
    lo = {k: min(l['x'] for l in v) for k, v in col.items()}
    st = {}
    for k, v in col.items():
        ts = sorted({round(l['top'], 1) for l in v})
        g = sorted(b - a for a, b in zip(ts, ts[1:]) if b - a > 2)
        st[k] = g[len(g) // 2] if g else 12.0
    # where entries of one line start, and whether titles with a number of their own ("12. …") have a page number on this page
    one = {
        k: [b['x'] for a, b in zip(v, v[1:]) if (a['num'] or a['unread']) and (b['num'] or b['unread'])]
        for k, v in col.items()
    }
    per = []  # page numbers from one numbered title to the next: one each, or sections under it
    for l in body:
        if NUMBERED.match(l['text']):
            per.append(0)
        if per and (l['num'] or l['unread']):
            per[-1] += 1
    lab = len(per) >= 3 and sum(n == 1 for n in per[:-1]) >= 0.7 * len(per[:-1])
    own = [
        n for n, l in enumerate(body) if WORD_NO.match(l['text'])
    ]  # the same for "CHAPTER 3 …": one page number each on most of them
    each = [sum(bool(m['num'] or m['unread']) for m in body[a:b]) for a, b in zip(own, own[1:])]
    chap = len(own) >= 3 and sum(n == 1 for n in each) >= 0.7 * len(each)
    big = [
        bool(l['num'] or l['unread']) for l in body if l['caps'] and NUMBERED.match(l['text'])
    ]  # chapters in capitals ("IV. TAXES …")
    bigs = sum(big) >= 2 and sum(big) >= 0.5 * len(big)
    small = sum(
        bool(a['num'] or a['unread'])
        and not (b['num'] or b['unread'])
        and b['h'] <= 0.9 * a['h']
        and a['pg'] == b['pg']
        for a, b in zip(body, body[1:])
    )
    usual = small >= 3 and small >= 0.5 * sum(bool(l['num'] or l['unread']) for l in body)
    groups, cur = [], []

    def gap(a, b):
        return b['top'] - a['top'] if (a['pg'], a['col']) == (b['pg'], b['col']) else None

    def close():
        nonlocal cur
        if cur:
            groups.append(cur)
        cur = []

    ls = [l for l in ls if l['toks']]
    run = []  # "S. Arthur Reed" in a title's second line opens with an initial, "B. Later Work" with a part's letter: an
    for l in ls + [None]:  #   initial is the one such line before the next numbered title, and no "II." follows it
        if l and LETTER.match(l['text']):
            run.append(l)
            continue
        if l and not l['label']:
            continue
        if (
            len(run) == 1
            and not (l and re.match(r'(?:II|VI|IV|XI)\.', l['text']))
            and not re.fullmatch(r'[A-Z]\.\s?', run[0]['text'])
        ):
            run[0]['initial'] = True
        run = []
    for i, l in enumerate(ls):
        nx, nx2 = (ls[i + 1 : i + 3] + [None, None])[:2]
        if l['keep']:
            close()
            groups.append([l])
            continue
        if first:
            if l['num'] or cur and gap(cur[-1], l) is None:
                close()
            cur.append(l)
            continue
        k = (l['pg'], l['col'])
        if (
            not cur
            and not (l['num'] or l['unread'])
            and groups
            and not groups[-1][-1]['keep']
            and _tail(groups[-1], l, nx, gap, col[k], names, usual)
        ):
            groups[-1].append(l)
            continue
        cur.append(l)
        if l['num'] or l['unread']:
            close()
            continue
        if (
            nx is None
            or nx['keep']
            or not (
                bigs
                and l['caps']
                and nx['caps']
                and NUMBERED.match(cur[0]['text'])
                and not nx['label']
                and nx['x'] > cur[0]['x'] + 4
                and (gap(l, nx) or 99) <= 1.3 * st[k]
            )
            and not _goes_on(
                cur,
                l,
                nx,
                nx2,
                gap(l, nx),
                max((m.get('tx1', 0) for m in col[k] if m is not l), default=0),
                lo[k],
                st[k],
                sum(abs(x - nx['x']) <= 3 for x in one[k]) >= 2,
                lab,
                right.get(k),
                chap
                and len(cur) == 1
                and WORD_NO.match(l['text'])
                and i
                and (up := gap(ls[i - 1], l))
                and gap(l, nx)
                and gap(l, nx) <= 0.85 * up,
            )
        ):
            close()
    close()
    out = []
    for g in groups:
        n = next((l['num'] for l in g if l.get('num')), None)
        parts = collections.defaultdict(set)
        for l in g:
            for u, k in l['chars']:
                parts[u].add(k)
        un = not n and any(l.get('unread') for l in g if not l['keep'])
        out.append(
            {
                'kind': 'keep' if g[0]['keep'] else 'entry' if n or un else 'heading',
                'lines': len(g),
                'text': ' '.join(l['text'] for l in g),
                'ls': g,
                'starts': g[0]['starts'],
                'parts': dict(parts),
                'number': n if not g[0]['keep'] else None,
                'unread': un,
                'page': g[0]['pg'],
                'top': g[0]['top'],
                'bottom': g[-1]['bottom'],
                'first': min(min(l['chars']) for l in g),
                **({'near': near} if (near := [l['text'] for l in g if l.get('near')]) else {}),
            }
        )
    return out


def _tail(prev, l, nx, gap, lines, names, usual):
    """An author's name (or a remark) under the title it belongs to, after the page number: closer to it than to the next line and
    set in from the entry's first line. lines: those of its page. A name that opens with an initial looks like a label ("B. History"),
    so it is taken under a title with a label of its own, or with two initials where at least 2 names above it on the page start.
    A name in small type under a larger title stands further off for its own height, and so does the title of a group of entries. That
    line is a name when most entries of the page have one and the white space above it is clearly the smaller (usual), or when 2 names
    before it have its size and place and it stands at least a little nearer to the title above (220r: at the same distance it may be a
    group's title). Else it stays loose, and review.md lists it. A line taken although the space above it is almost the space below (more than
    NEAR of it) is marked near: review.md lists it too, since a group's title could stand there."""
    if not prev:
        return False
    if (
        l['label']
        and not (prev[0]['label'] and INITIALS.match(l['text']))
        and not (
            TWO_INITIALS.match(l['text']) and sum(bool(m.get('tail')) and abs(m['x'] - l['x']) <= 3 for m in lines) >= 2
        )
    ):
        return False
    a = gap(prev[-1], l)
    inset = l['x'] - prev[0]['x']
    near = False
    if a is None or inset < 4:
        return False
    b = gap(l, nx) if nx is not None else None
    if a > 1.8 * l['h']:
        up, down = l['top'] - prev[-1]['bottom'], nx['top'] - l['bottom'] if b is not None else 0
        like = sum(abs(h - l['h']) <= 0.5 and abs(x - inset) <= 5 for h, x in names) >= 2
        if (
            l['h'] > 0.9 * prev[-1]['h']
            or up > prev[-1]['h']
            or not (usual and up <= 0.75 * down or like and (b is None or up <= 0.97 * down))
        ):
            return False
        near = like and b is not None and up > NEAR * down and not (usual and up <= 0.75 * down)
        b = None
    more = (
        nx is not None
        and not (nx.get('num') or nx.get('unread'))
        and (nx['text'][:1].islower() or OPEN_END.search(l['text']))
    )  # the names go on in the next line; one with a page number ends a title that starts here
    if b is not None and not (more and prev[-1].get('num')):
        if a > 0.95 * b:
            return False
        near = a > NEAR * b
    if not (prev[-1].get('num') or prev[-1].get('unread') or prev[-1].get('tail')):
        return False
    l['tail'] = True
    l['near'] = near
    names.append((round(l['h'], 1), round(inset, 1)))
    return True


def _goes_on(cur, l, nx, nx2, g, lim, lo, step, starts, labelled, right, chapter=False):
    """The title goes on in the next line. nx2: the line after that one; lim: where the other titles of the page end at most; starts: entries of one line start
    where the next line starts; labelled: titles with numbers of their own have page numbers here; right: the line of page numbers;
    chapter: "CHAPTER 3 …" without a page number, nearer to the next line than to the one above, where chapters have one page number each."""
    if g is None:
        return False
    if l['label_only']:
        return True
    if nx['label'] and not nx['text'][:1].islower():
        return bool(
            nx.get('initial')
            and OWN_NO.match(cur[0]['text'])
            and g <= 1.3 * step
            and l['tx1'] + nx['first_w'] > lim - 0.25 * (lim - lo)
        )
    if OPEN_END.search(l['text']) or nx['text'][:1] == '(':
        return True
    if (
        nx['text'][:1].islower() and not nx['label']
    ):  # not when two entries in lower case, each with its page number, stand set in under a group's title
        return not (
            nx2 is not None
            and not nx2['keep']
            and nx2['text'][:1].islower()
            and nx['num']
            and nx2['num']
            and abs(nx['x'] - nx2['x']) <= 3
            and nx['x'] > l['x'] + 4
        )
    if l['caps'] and not nx['caps'] or nx['caps'] and not l['caps'] and PART_LINE.match(cur[0]['text']):
        return False  # "Part Two: The Hills" over an entry in capitals
    if g < 0.8 * step and g <= 1.8 * l['h']:
        return True
    if labelled and NUMBERED.match(cur[0]['text']) and g <= 1.3 * step:
        return True
    if chapter and nx['num'] and g <= 1.3 * step:
        return True
    if right is not None and l['tx1'] >= lo + 0.8 * (right - lo) and l['caps'] == nx['caps'] and g <= 1.3 * step:
        return True
    if l['caps'] and re.match(r'(?:AND|OF|OR|FROM|FOR|IN|TO|WITH|BY)\b', nx['text']) and g <= 1.3 * step:
        return True
    if starts:
        return False
    if l['tx1'] + nx['first_w'] > lim - 0.1 * (lim - lo) and g <= 1.3 * step:
        return True
    if len(cur) > 1 and nx['x'] >= cur[0]['x'] + 4 and l['x'] >= cur[0]['x'] + 4 and g <= 1.1 * step:
        return True
    mid = lambda m: (m['x'] + m['x1']) / 2  # lines centred over one another, away from the margin
    return (
        abs(mid(l) - mid(nx)) <= 4
        and min(l['x'], nx['x']) > lo + 15
        and not (nx.get('num') or nx.get('unread'))
        and g <= 1.3 * step
    )
