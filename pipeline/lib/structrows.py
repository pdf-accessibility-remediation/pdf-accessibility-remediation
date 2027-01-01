"""lib/structrows.py: the pipeline's own checks of problems the AI reports only sometimes (#227, 124b). A report only: nothing
here changes a tag, a page or the text, and nothing is hidden because of it. verify.py gives it each page's printed lines
(the lines it already groups for lib/pagenums.py) and its own owner lookup; report.py turns the result into counted items.

    page_entry(lines, page, vt, vh)                         one page's lines as this module keeps them
    find(pages, owner_of, chain_of, page_types, skip, ink)  the findings: {'unreachable', 'heads', 'contents', 'notes',
                                                            'backmatter', 'labels'}

A character is read when its run has an MCID, is no artifact and an element owns it (owner_of). The checks:
    unreachable  a page with printed ink and no character read, no Figure, Formula or Table on it, and not already listed by
                 verify's own untagged checks (skip): text a screen reader can't reach
    heads        the top line or the bottom line inside the area band rules reach (lib/bands.py's reach(), the one area apply.py
                 hides in: 137b), every run read, not owned by a heading or a link, whose words (page numbers at either end removed,
                 at least two words or 8 letters) are the top or bottom line of at least 4 pages: a running head still read.
                 A bottom line close to the text that isn't in one place on at least 4 pages goes to 'close' instead (feet()):
                 probably the text's own last line, so report.py lists it and doesn't count it
    maybe        a top or bottom line that carries the page's own number and whose words don't come back often enough for 'heads', or
                 that a heading owns (one_page()); report.py adds the pages the digest calls unclear (possible_heads()).
                 'read_edges': the pages whose first or last line is read
    contents     a page in the first fifth of the book with "contents" or "table of contents" among its first 4 lines and no
                 TOC or TOCI element
    notes        a page of a notes section (after the first third: a first-4-lines line "notes", "endnotes" or "notes to …"),
                 holding L/LI and no Note
    backmatter   a page of an index section with no Index element, or of a bibliography, references or works-cited section
                 with no BibEntry (after the middle of the book)
    labels       a read line that is only "chapter/part/appendix/book + a number", all that its P says (lib/labeljoin.py), directly above a heading
    items        a contents item (TOCI) that appears to hold several entries: crowded(), from the characters verify.py gives it
    built        the contents pages apply.py built from their printed lines (lib/contents.py), read again by verify.py: {'page',
                 'items', 'entries' (the items with a page number, also one that could not be read: review.md's count), 'no_page' (items
                 without a page number that could be read), 'problems'}. Those it left as they were join 'contents'
    notes_built  the endnotes apply.py built from their printed lines (lib/notelines.py), read again by verify.py: {'pages', 'notes',
                 'tag_pages', 'headed', 'left' (the pages of notes left as paragraphs), 'problems', 'problem_pages', 'after',
                 'tagged_early' (pages printed after the first note, with text tagged before it)}. For the notes at the chapters' ends also
                 'on' (every page they stand on), 'chapters' (how many), 'maybe' (pages with a mark after a last note that may be a misread
                 number), 'goes_on' (pages where a count goes on past what was read), 'last_note' (pages where a last note took in text
                 that had a tag of its own). 'named' (the AI's range, when the notes were followed past it or ended before it),
                 'stopped' (where they were taken to end, and why), 'at_chapters' (the notes at chapters' ends outside the AI's range,
                 in the same form), 'not_followed' (the pages past the AI's range could not be read)
    starred      a page with a line that opens with *, ** or *** in its lower part, a gap above it and words after it, held by no Note:
                 a row when 5 pages have one
    footnotes    a page with such a line that is a footnote for sure (_footnote()), a gap above it or not: a row on any number of pages
A section runs from its heading to the next heading of another kind, or to a page that opens with another H1–H3; a bibliography
ends at a heading above its own, and at one of its own level only when it doesn't name a part of a bibliography ("Archives") and
no references follow it or a later heading of that level (212b, 220r). The same PDF always gives the same result. A line's
text has spaces from the gaps between its glyphs (lib/gaptext.py, as apply.py reads a line: 137b Fix 2), since most PDFs draw no space glyphs: "46 BOMBS FALL", "Chapter 3", "Table of Contents"."""

import re, collections
from typing import Any
from lib import gaptext, bands, labeljoin, notapplied, topics
from lib.workorder_check import pages_named

REPEAT = 4
APART, ALIGN = 1.1, 3.0  # a running foot: times the page's usual line step below the text; pt between its places
NUMWORD = r'(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)'
ROMAN = r'[ivxlcdm]+'
PAGENUM = re.compile(rf'^[\W_]{{0,2}}(?:\d{{1,4}}|{ROMAN})[\W_]{{0,2}}$', re.I)
LABEL = re.compile(rf'^(?:chapter|part|appendix|book)\s+(?:\d{{1,3}}|{ROMAN}|{NUMWORD}|[a-z])\.?$', re.I)
CONTENTS = re.compile(r'^(?:table\s+of\s+)?contents$', re.I)
SECT = {
    'notes': re.compile(r'^(?:notes|endnotes|notes\s+to\s+.{0,40})$', re.I),
    'index': re.compile(r'^(?:general\s+|subject\s+)?index$', re.I),
    'bib': re.compile(r'^(?:selected\s+)?(?:bibliography|references|works\s+cited|literature\s+cited)$', re.I),
    'other': re.compile(
        r'^(?:glossary|appendix.*|about the authors?|(?:about the |notes on (?:the )?|list of )?contributors|(?:\w+ )?credits)$',
        re.I,
    ),
}
_PART = (
    r'(?:(?:primary|secondary|archival|manuscript|unpublished|published|printed|oral|online|electronic|official|government|other)\s+'
    r'(?:sources|materials|works|collections|documents|records|publications|histories)|archives|manuscripts|newspapers|magazines|journals'
    r'|periodicals|interviews|books|articles|theses|dissertations|websites|libraries|collections)'
)
PART = re.compile(
    rf'^(?:[a-z]\.?\s+)?{_PART}(?:\s+(?:and\s+)?{_PART})*(?:\s+consulted)?$', re.I
)  # what a bibliography calls its own parts ("A. Archives"), whose lines may have no year
READING = re.compile(
    r'^(?:(?:suggestions\s+)?for\s+)?(?:further|suggested)\s+readings?$|^literature$', re.I
)  # another chapter's own list, under a name that opens no section here
HEADING = re.compile(r'H[1-6]?')
SHOWN = 12  # pages named in a row before "and N more"
STAR = re.compile(
    r'^\s*\*(?:\s?\*){0,2}\s*(?=[A-Z"“‘\'(\[])'
)  # a note marked with stars, not with a number: numbered lines are mostly lists
STAR_PAGES, STAR_LINES, STAR_FROM, STAR_GAP = (
    5,
    10,
    0.4,
    1.4,
)  # pages for a row; lines on the page; its place on the page; line steps above it
STARRED_WORD = re.compile(
    r'[^\W\d_][.,;:!?"”’\')\]]*\s?\*(?!\w)'
)  # a word that carries a star: where a starred note belongs
STAR_FOOT, STAR_TYPE, CELL_GAP = (
    0.8,
    1.1,
    2.0,
)  # where the page's text ends at least; the largest type under a footnote; a table row's gaps, in type heights
YEAR = re.compile(r'(?<!\d)(?:1[5-9]|20)\d\d[a-z]?(?!\d)')
INTEXT = re.compile(r'[^\W\d_]\.?\s(?:1[5-9]|20)\d\d[a-z]?(?=[;)])')  # "(Doe 1964)": running text naming a source
CITED = re.compile(
    r"^\W{0,3}(?:\d{1,3}[.)]\s+)?(?:(?:[a-z]{1,3}|[A-Z][\w'’-]+)\s){0,2}[^\W\d_][\w'’\-]+,\s+\W?(?P<next>[^\W\d_])"
)  # "Doe, J.", "de la Cruz, Ana"
INDEXED = re.compile(r',\s\d{1,3}(?:\s?[,;–-]|\s|$)')  # "Doe, John, 26, 261–262": an index's entry
DASHED = re.compile(r'^\s*(?:[-–—_]\s?){2,}')  # the same author again: "———. 1970."
TOLD = re.compile(
    r'\b(?:in|by|of|since|until|from|to|and|before|after|during|between|the|early|late)\s(?:1[5-9]|20)\d\d(?!\d)', re.I
)  # "In 1950 the …": a year running text tells
REF_LINES, REF_FEW, REF_SHARE = (
    40,
    5,
    0.15,
)  # lines read under a heading; lines before a next heading ends them; the share that read as references
REF_AHEAD = 5  # pages looked through for a later part of the same bibliography


def clean(s):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s.]', ' ', s or '')).strip()


_RV = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}


def value(t):
    """('a', n) for an arabic page number, ('r', n) for a roman one, (None, None) otherwise."""
    s = re.sub(r'[^0-9A-Za-z]', '', t or '')
    if s.isdigit():
        return 'a', int(s)
    if s and re.fullmatch(ROMAN, s.lower()):
        s = s.lower()
        return 'r', sum(-_RV[ch] if i + 1 < len(s) and _RV[s[i + 1]] > _RV[ch] else _RV[ch] for i, ch in enumerate(s))
    return None, None


def strip_num(s):
    """A line's words without a page number at either end ("262 Notes" -> "Notes")."""
    w = clean(s).split()
    while len(w) > 1 and PAGENUM.match(w[0]):
        w = w[1:]
    while len(w) > 1 and PAGENUM.match(w[-1]):
        w = w[:-1]
    return ' '.join(w)


def head_key(s):
    """A running head's words without a page number at either end, compared without spaces (137b: "T H E STAGE" and
    "THE STAGE" are one head), or None when too short to tell (one word under 8 letters). A single letter beside another single
    letter is part of a letter-spaced word ("F A L L"), never a roman page number."""
    w = clean(s).split()
    spaced = lambda i, j: len(w) > 1 and len(w[i]) == 1 and len(w[j]) == 1 and w[i].isalpha() and w[j].isalpha()
    while w and PAGENUM.match(w[0]) and not spaced(0, 1):
        w = w[1:]
    while w and PAGENUM.match(w[-1]) and not spaced(-1, -2):
        w = w[:-1]
    k = ''.join(w).lower()
    return k if (len(w) >= 2 or len(re.sub(r'\W', '', k)) >= 8) else None


def page_entry(lines, page, vt, vh, edges=(None, None), vx=0):
    """lines: verify.py's printed lines of one output page, [top, bottom, chars] in reading height order. Keeps the first 4 and
    the last line (text with spaces from gaps, place from the visible top, runs) and the runs of every character, for find().
    edges: lib/bands.py's edge_tops() of the page; 'reach' says whether the line lies in the band rules' area at the top or
    the bottom (bands.reach(): 'band', 'zone' or None). vx: the visible page's left edge; on a page whose text is all hidden from
    screen readers, 'hidden' keeps where each character stands on the visible page (x0, top, x1, bottom), so the page's other ink
    can be told from it."""

    def one(L):
        cs = sorted((c for c in L[2] if c['text'].strip()), key=lambda c: c['x0'])
        top0 = min((c['top'] for c in cs), default=L[0])
        s = next(
            (c for c in cs if c['text'] == '*' and c['top'] - top0 <= 0.5 * (c['bottom'] - c['top'])), None
        )  # small notes set tight are read
        own = [
            c for c in cs if s and abs(c['top'] - s['top']) <= 0.5 * (s['bottom'] - s['top'])
        ]  # as one line: the star's own words
        return {
            **({'star_text': gaptext.gap_text(own)} if own else {}),
            'text': gaptext.gap_text(cs),
            **({'x': (cs[0]['x0'], max(c['x1'] for c in cs))} if cs else {}),
            'top': (L[0] - vt) / vh if vh else 0,
            'bottom': (L[1] - vt) / vh if vh else 1,
            'top_pt': round(L[0] - vt, 2),
            'bottom_pt': round(L[1] - vt, 2),
            'vh': round(vh, 2),
            **_type(cs),
            'reach': {b: bands.reach(b, top0, vt, vt + vh, edges) for b in ('top', 'bottom')},
            'runs': sorted({(c.get('mcs'), c.get('mcid'), c.get('tag') == 'Artifact') for c in cs}, key=str),
        }

    ls = [one(L) for L in lines]
    ls = [x for x in ls if x['text']]
    if ls:
        ls[-1]['apart'] = _apart(ls)
    labels = [(x, ls[j + 1] if j + 1 < len(ls) else None) for j, x in enumerate(ls) if LABEL.match(clean(x['text']))]
    runs = sorted({r for x in ls for r in x['runs']}, key=str)
    star, foot = _starred(ls), _footnote(ls)
    return {
        'page': page,
        'first': ls[:4],
        'last': ls[-1:],
        'above_last': ls[-2:-1],
        'labels': labels,
        'runs': runs,
        'lines': [(x['runs'], refers(x['text']), _names(x['text'])) for x in ls],
        **({'star': star['runs']} if star else {}),
        **({'footnote': foot} if foot else {}),
        **(
            {
                'hidden': [
                    (c['x0'] - vx, c['top'] - vt, c['x1'] - vx, c['bottom'] - vt)
                    for L in lines
                    for c in L[2]
                    if c['text'].strip()
                ]
            }
            if runs and all(a for _s, _m, a in runs)
            else {}
        ),
    }


def _starred(ls):
    """The page's first line that opens with a star and reads as a note (#227): in the lower part of the page, not its last line,
    set apart from the line above it, with at least three words after the mark (a stray "*H" is none). None without one."""
    if len(ls) < STAR_LINES:
        return None
    tops = [x['top_pt'] for x in ls]
    steps = sorted(b - a for a, b in zip(tops, tops[1:]))
    step = steps[len(steps) // 2]
    for a, x in zip(ls, ls[1:-1]):
        if x['top'] < STAR_FROM or not x['top_pt'] - a['top_pt'] >= STAR_GAP * step > 0:
            continue
        for t in (x['text'], x.get('star_text', '')):
            m = STAR.match(t)
            words = re.findall(r'\w+', t[m.end() :]) if m else []
            if len(words) >= 3 and sum(len(w) > 1 and w.isalpha() for w in words) >= 2:
                return x
    return None


def _type(cs):
    """A line's type size (its middle character's height) and whether its words stand in columns, as a table row's do."""
    hs = sorted(c['bottom'] - c['top'] for c in cs)
    if not hs:
        return {}
    h = hs[len(hs) // 2]
    return {'type': h, 'cells': any(b['x0'] - a['x1'] > CELL_GAP * h for a, b in zip(cs, cs[1:]))}


def _footnote(ls):
    """A line that is a starred footnote for sure, on however few pages the book has them (#227, 212b), as (its runs, the runs of the
    lines above whose words carry a star), or None: at least three real words after the mark, a word above it that carries a star
    (not in a line set as a table's row: a table's note isn't the page's), no larger type under it, and the page's text ends at its foot."""
    if len(ls) < STAR_LINES or ls[-1]['bottom'] < STAR_FOOT:
        return None
    for i, x in enumerate(ls):
        t = (
            next((t for t in (x['text'], x.get('star_text', '')) if STAR.match(t)), None)
            if x['top'] >= STAR_FROM
            else None
        )
        if t is None or sum(len(w) > 2 for w in re.findall(r'[^\W\d_]+', t)) < 3:
            continue
        if any(y['type'] > STAR_TYPE * x['type'] for y in ls[i:] if len(y['text'].replace(' ', '')) >= 8):
            continue
        if any(y['cells'] and STARRED_WORD.search(y['text']) for y in ls[:i]):
            continue
        at = [y['runs'] for y in ls[:i] if STARRED_WORD.search(y['text'])]
        if at:
            return x['runs'], at
    return None


def refers(t):
    """How far a line reads as part of a list of references: 1 when it opens with a name turned round or a dash; a half when it holds
    a year, which running text has too (220r), but not as in "in 1950" or "(Doe 1964)"; else 0."""
    m = CITED.match(t)
    if DASHED.match(t) or m and m['next'].isupper() and not INDEXED.search(t):
        return 1
    return 0.5 if YEAR.search(TOLD.sub('', INTEXT.sub('', t))) else 0


def _names(t):
    """What a line names when it is a heading: a 'section' of the book (SECT, READING), a 'part' of a bibliography (PART), or None."""
    s = strip_num(t)
    return 'section' if any(rx.match(s) for rx in (*SECT.values(), READING)) else 'part' if PART.match(s) else None


def _apart(ls):
    """The page's last line stands clearly apart from the text: farther below the line above it than APART times the page's usual
    step from line to line. With too few lines to know the usual step, more than half its own height of space above it."""
    if len(ls) < 2:
        return True
    b = [x['bottom_pt'] for x in ls]
    steps = sorted(y - x for x, y in zip(b[1:-1], b[2:-1]))
    L = ls[-1]
    if len(steps) > 2:
        return b[-1] - b[-2] > APART * steps[len(steps) // 2]
    return L['top_pt'] - b[-2] > 0.5 * (L['bottom_pt'] - L['top_pt'])


def feet(cands):
    """The keys of repeated bottom lines ((page, where, line)) that are running feet: at least REPEAT of the repeats stand apart
    from the text (_apart), or have their left edge, centre or right edge in one place, within ALIGN. Words that only happen to
    end several pages (the name a letter writer signs with) do neither."""
    by = collections.defaultdict(list)
    for _p, where, L in cands:
        if where == 'bottom' and head_key(L['text']):
            by[head_key(L['text'])].append(L)
    out = set()
    for k, Ls in by.items():
        xs = [L['x'] for L in Ls if L.get('x')]
        if sum(1 for L in Ls if L.get('apart', True)) >= REPEAT or any(
            sum(1 for w in at if abs(w - v) <= ALIGN) >= REPEAT
            for at in ([a for a, _b in xs], [(a + b) / 2 for a, b in xs], [b for _a, b in xs])
            for v in at
        ):
            out.add(k)
    return out


STATES = ('text', 'loose', 'Figure', 'Formula', 'Table', 'held', 'ink', 'hidden', 'blank')
INK = 0.001  # of the page: less is a speck, not print


def page_states(pages, owner_of, held, light):
    """What stands on every page, {state: [pages]}, with "text" as ranges [first, last] (#227): the facts behind an AI deferral that
    says a page has no tagged text (page_notes()). Worked out on every page, also on those find() leaves to other checks. held(page):
    the types of every element holding something on the page, and of the elements above them; light(page, boxes): the share of the
    rendered page that isn't white, light grey counted too, with the boxes painted over. The first that is true:
        text      a tag holds a character
        loose     a character that no tag holds and that isn't hidden
        Figure, Formula, Table   the page holds one, so it isn't blank, however faint it is printed
        held, ink   something is printed, held by another tag, or by none
        hidden    every character is hidden from screen readers, and nothing else is printed
        blank     none of these"""
    out = {}
    for x in pages:
        p = x['page']
        on = held(p)
        if any(m is not None and not a and owner_of(p, s, m) is not None for s, m, a in x['runs']):
            st = 'text'
        elif any(not a for _s, _m, a in x['runs']):
            st = 'loose'
        else:
            st = next((t for t in ('Figure', 'Formula', 'Table') if t in on), None)
            if st is None:
                st = (
                    ('held' if on else 'ink')
                    if light(p, x.get('hidden') or []) > INK
                    else 'hidden'
                    if x['runs']
                    else 'blank'
                )
        out.setdefault(st, []).append(p)
    if out.get('text'):
        out['text'] = _ranges(out['text'])
    return out


def _edge(x, where):
    """The page's first or last line that holds more than a page number, or None."""
    ls = x['first'][:2] if where == 'top' else [*(x.get('last') or []), *(x.get('above_last') or [])]
    return next((L for L in ls if not PAGENUM.match(clean(L['text']).replace(' ', ''))), None)


def _ends(L):
    """The page numbers a line may carry: the figure at either end of it."""
    w = clean(L['text']).split()
    return {v for t in (w[:1] + w[-1:]) if PAGENUM.match(t) and (v := value(t))[0]}


def one_page(pages, read, chain):
    """(the lines that look like a running head although their words don't come back on REPEAT pages, the pages whose first or last line
    is read, {'top'|'bottom': [[first, last]]}) (#227, 199d Gap 2). Such a line has at least 4 letters and, at one end, the page's own
    number in the book's sequence, which every page's first and last line sets, the hidden ones too. Not a chapter's label, a contents
    entry, or the text's own last line; and page 1 carries no running head, so a 1 there is the chapter's. A report only."""
    seq = collections.defaultdict(set)
    for x in pages:
        for L in x['first'][:2] + (x.get('last') or []) + (x.get('above_last') or []):
            for c, v in _ends(L):
                seq[(c, v - x['page'])].add(x['page'])
    off = {}
    for c in ('a', 'r'):
        o, ps = max(
            ((o, ps) for (k, o), ps in seq.items() if k == c), key=lambda t: (len(t[1]), -t[0]), default=(None, ())
        )
        if len(ps) >= 3:
            off[c] = o
    out, on = [], {'top': [], 'bottom': []}
    for x in pages:
        for where in on:
            L = _edge(x, where)
            if not L or not (L.get('reach') or {}).get(where) or not read(x['page'], L['runs']):
                continue
            on[where].append(x['page'])
            if (
                sum(ch.isalpha() for ch in strip_num(L['text'])) < 4
                or LABEL.match(clean(L['text']))
                or where == 'bottom'
                and not L.get('apart', True)
            ):
                continue
            if not any(v - x['page'] == off.get(c) and (c, v) != ('a', 1) for c, v in _ends(L)) or {
                'TOC',
                'TOCI',
            } & set(chain(x['page'], L['runs'])):
                continue
            out.append({'page': x['page'], 'zone': where, 'text': L['text'][:80]})
    return out, {w: _ranges(ps) for w, ps in on.items() if ps}


def find(pages, owner_of, chain_of, page_types, skip=frozenset(), ink=None):
    """pages: page_entry() for every page, in order. owner_of(page, stream, mcid) -> the element over a run or None;
    chain_of(element) -> its standard types from itself up to the root; page_types(page) -> the types of every element owning
    content on the page (figures included); skip: pages verify already lists as untagged; ink(page) -> the share of dark pixels
    on the rendered page (only asked for pages with nothing read)."""
    N = len(pages)

    def read(page, runs):
        return bool(runs) and all(m is not None and not a and owner_of(page, s, m) is not None for s, m, a in runs)

    def own_chain(page, runs):
        for s, m, a in runs:
            o = None if m is None or a else owner_of(page, s, m)
            if o is not None:
                c = list(chain_of(o) or [])
                n = next((i for i, t in enumerate(c) if t not in ('Span', 'Reference', 'Link')), 0)
                return (
                    c[n:] if 'Link' in c[:n] and HEADING.fullmatch(c[n] or '') else c
                )  # #227: a heading that is a link is read as the heading
        return []

    def own_type(page, runs):
        return (own_chain(page, runs) or [None])[0]

    def block_type(page: int, runs: list[tuple]) -> str | None:
        """The type of the tag that a line belongs to: its words may stand in a Span (spoken text, a language), a Reference or a Link inside it."""
        for s, m, hidden in runs:
            owner = None if m is None or hidden else owner_of(page, s, m)
            if owner is not None:
                return next((t for t in chain_of(owner) or [] if t not in ('Span', 'Reference', 'Link')), None)
        return None

    def types(x):
        t = set(page_types(x['page']))
        for s, m, a in x['runs']:
            o = None if m is None or a else owner_of(x['page'], s, m)
            if o is not None:
                t.update(chain_of(o))
        return t

    out = {
        'unreachable': [],
        'heads': [],
        'close': [],
        'numbers': [],
        'contents': [],
        'notes': [],
        'backmatter': [],
        'labels': [],
        'starred': [],
        'footnotes': [],
    }
    # unreachable text
    for x in pages:
        if x['page'] in skip or any(
            m is not None and not a and owner_of(x['page'], s, m) is not None for s, m, a in x['runs']
        ):
            continue
        if {'Figure', 'Formula', 'Table'} & set(page_types(x['page'])):
            continue
        if ink is not None and (ink(x['page']) or 0) > INK:
            out['unreachable'].append(x['page'])
    # running heads still read
    cands = []
    for x in pages:
        for where, L in (('top', (x['first'] or [None])[0]), ('bottom', (x['last'] or [None])[0])):
            if not L or not read(x['page'], L['runs']):
                continue
            if not (L.get('reach') or {}).get(where):
                continue  # 137b: the one area band rules reach (lib/bands.py)
            cands.append((x['page'], where, L))
    # page numbers in the book's page sequence (70c's report gets those its own zones miss)
    pn = [
        (p, where, L, value(L['text']))
        for p, where, L in cands
        if PAGENUM.match(clean(L['text']).replace(' ', '')) and len(clean(L['text'])) <= 8
    ]
    off = {}
    for cls in ('a', 'r'):
        d = collections.Counter(v - p for p, _w, _L, (c, v) in pn if c == cls)
        if d and d.most_common(1)[0][1] >= 3:
            off[cls] = d.most_common(1)[0][0]  # an offset needs 3 numbers that agree
    for p, where, L, (c, v) in pn:
        if c and v - p == off.get(c):
            o = next((owner_of(p, s, m) for s, m, a in L['runs'] if m is not None and not a), None)
            out['numbers'].append(
                {
                    'page': p,
                    'zone': where,
                    'text': re.sub(r'\s+', '', L['text']),
                    'top': L['top_pt'],
                    'bottom': L['bottom_pt'],
                    'vh': L['vh'],
                    'chain': sorted(set(chain_of(o) or [])) if o is not None else [],
                }
            )
    keys = collections.Counter(head_key(L['text']) for _, _, L in cands if head_key(L['text']))
    foot = feet(cands)
    for p, where, L in cands:
        k = head_key(L['text'])
        c = clean(L['text'])
        if not k or keys[k] < REPEAT or (PAGENUM.match(c.replace(' ', '')) and len(c) <= 8):
            continue
        t = own_type(p, L['runs'])
        if t is None or HEADING.fullmatch(t) or t == 'Link':
            continue
        close = (
            where == 'bottom' and k not in foot and not L.get('apart', True)
        )  # probably the text's own last line: listed, not counted
        out['close' if close else 'heads'].append({'page': p, 'zone': where, 'text': L['text'][:80]})
    out['maybe'], out['read_edges'] = one_page(pages, read, own_chain)
    # contents
    for x in pages[: max(3, N // 5)]:
        if any(CONTENTS.match(strip_num(L['text'])) for L in x['first']) and not ({'TOC', 'TOCI'} & types(x)):
            out['contents'].append(x['page'])
    # notes and back matter, section by section. 137b: with spaces read, a running head ("384 APPENDIX I" over a bibliography)
    # would name a section on every page it stands on: while a section is open, a top line inside the band area whose words
    # repeat there on REPEAT or more pages never switches it (it may still open one: a section's own opening heading can sit
    # there); and an index or a bibliography also ends at a first line in a Span inside an H1–H3 (sands' "PART IV")
    tops = collections.Counter(
        head_key(x['first'][0]['text']) for x in pages if x['first'] and (x['first'][0].get('reach') or {}).get('top')
    )

    def furniture(L):
        return (
            bool((L.get('reach') or {}).get('top'))
            and tops[head_key(L['text']) or ''] >= REPEAT
            and bool(head_key(L['text']))
        )

    # 212b: a bibliography ends at a heading of a higher level than its own, wherever it stands on the page; and at one of its own level
    # (H1 or H2 when its own isn't known), or that opens a page, only when what follows doesn't read as references ("Primary Sources").
    # 220r: "Archives" over lines without years stays inside, by its name or because a later heading of its level has references under it
    level = lambda runs, p, deep=1: next(
        (int(t[1:] or 3) for t in own_chain(p, runs)[:deep] if HEADING.fullmatch(t or '')), None
    )

    def references(i, j, h):
        """The lines under the heading of level h at line j of page i, up to the next one of its level or above, read as references."""
        got = []
        for x in pages[i:]:
            for runs, r, _name in (x.get('lines') or [])[j:]:
                if not read(x['page'], runs):
                    continue
                n = level(runs, x['page'], 3)
                if not n:
                    got.append(r)
                if len(got) == REF_LINES or n and n <= h and len(got) >= REF_FEW:
                    return sum(got) >= REF_SHARE * len(got)
            j = 0
        return bool(got) and sum(got) >= REF_SHARE * len(got)

    def goes_on(i, j, h):
        """A heading of level h after line j of page i has references under it: a later part of the same bibliography. Looks no farther
        than a heading above that level, or one that names a section of its own (the next chapter's "References")."""
        for q, x in enumerate(pages[i : i + REF_AHEAD], i):
            for m, (runs, _r, name) in enumerate(x.get('lines') or []):
                n = level(runs, x['page'], 3) if m > j else None
                if not n or n > h:
                    continue
                if n < h or name == 'section':
                    return False
                if references(q, m, h):
                    return True
            j = -1
        return False

    def ends(i, own):
        """The line of page i whose heading ends the bibliography opened at heading level own (None: not known), or None."""
        x = pages[i]
        for j, (runs, _r, name) in enumerate(x.get('lines') or [(L['runs'], 0, None) for L in x['first'][:1]]):
            h = level(runs, x['page'], 1 if j else 3)
            if h and (
                own
                and h < own
                or (h <= (own or 2) or not j and h <= 3)
                and name != 'part'
                and not references(i, j, h)
                and not goes_on(i, j, h)
            ):
                return j
        return None

    cur = own = None
    for i, x in enumerate(pages):
        was, last = cur, False
        fl = x['first'] if cur is None else [L for L in x['first'] if not furniture(L)]
        k = next((k for k, rx in SECT.items() if any(rx.match(strip_num(L['text'])) for L in fl)), None)
        opener = x['first'][0] if x['first'] else None  # the page's first line, as 124b measured it
        if k and k != cur and (k == 'notes' and i > N // 3 or k in ('index', 'bib') and i > N // 2 or k == 'other'):
            cur = k
        elif k and k != cur:
            cur = None
        elif (
            not k
            and cur in ('index', 'notes', 'other')
            and opener
            and any(
                re.fullmatch(r'H[1-3]?', t or '')
                for t in (
                    own_chain(x['page'], opener['runs'])[:3]
                    if cur == 'index'
                    else [own_type(x['page'], opener['runs'])]
                )
            )
        ):
            cur = None  # a page that opens with another heading ends the section; an index or a
            # bibliography also at a Span in an H1 (sands' "PART IV"), notes as 124b
            # measured them (their chapter subheads stay inside)
        elif not k and cur == 'bib' and (at := ends(i, own)) is not None:
            above = [r for runs, r, _name in (x.get('lines') or [])[:at] if read(x['page'], runs)]
            last = len(above) >= REF_FEW and sum(above) >= REF_SHARE * len(
                above
            )  # the list's last entries stand above the heading
            if not last:
                cur = None
        if cur == 'bib' and was != 'bib':
            own = min(
                (h for L in fl if SECT['bib'].match(strip_num(L['text'])) and (h := level(L['runs'], x['page'], 3))),
                default=None,
            )
        t = types(x)
        if cur == 'notes' and ({'L', 'LI'} & t) and 'Note' not in t:
            out['notes'].append(x['page'])
        if cur in ('index', 'bib') and any(not a and m is not None for _s, m, a in x['runs']):
            if cur == 'index' and 'Index' not in t:
                out['backmatter'].append({'page': x['page'], 'kind': 'index'})
            if cur == 'bib' and 'BibEntry' not in t:
                out['backmatter'].append({'page': x['page'], 'kind': 'bibliography'})
        if x.get('star') and cur not in (
            'notes',
            'index',
            'bib',
        ):  # a starred note a screen reader reads as ordinary text
            over = [
                set(chain_of(o) or [])
                for o in (owner_of(x['page'], s, m) for s, m, a in x['star'] if m is not None and not a)
                if o is not None
            ]
            if over and not any({'Note', 'TOC', 'TOCI', 'Index', 'BibEntry'} & c for c in over):
                out['starred'].append(x['page'])
        if x.get('footnote') and cur not in (
            'notes',
            'index',
            'bib',
        ):  # one that is a footnote for sure; a table's note is none
            note, at = own_chain(x['page'], x['footnote'][0]), [own_chain(x['page'], r) for r in x['footnote'][1]]
            if (
                note
                and not {'Note', 'TOC', 'TOCI', 'Index', 'BibEntry', 'Table'} & set(note)
                and not any('Table' in c for c in at)
            ):
                out['footnotes'].append(x['page'])
        if last:
            cur = None
    # chapter labels apart from their titles
    for x, L, nxt in labeljoin.whole_labels(pages, owner_of):
        if not read(x['page'], L['runs']) or block_type(x['page'], L['runs']) != 'P':
            continue
        if HEADING.fullmatch(block_type(x['page'], nxt['runs']) or ''):
            out['labels'].append({'page': x['page'], 'text': L['text'][:40]})
    return out


def named(line, rules, any_band=frozenset()):
    """The band text rule (1-based number) whose pattern matches a running-head line on its page and side, or None. rules: the
    work order's text rules. any_band: the numbers of rules without a top or bottom band that may name it too (135c)."""
    for ri, r in enumerate(rules or []):
        if ri + 1 in any_band and (r.get('band') or 'any') == 'any':
            pass
        elif r.get('band') not in ('top', 'bottom') or r.get('band') != line['zone']:
            continue
        pg = r.get('pages') or [0, 0]
        if line['page'] not in pages_named(pg):
            continue
        try:
            rxs = gaptext.rule_patterns(r.get('regex', '.*'))
        except re.error:
            continue
        t = line['text']  # 135c: spaces optional, as apply.py matches the rules (gaptext.rule_patterns)
        if any(x.fullmatch(v) for x in rxs for v in (t, re.sub(r'\s+', ' ', t), re.sub(r'\s+', '', t))):
            return ri + 1
    return None


def close(found, rules):
    """The repeated last lines that are probably text (find()'s 'close') and that no hiding rule names: listed, not counted."""
    every = frozenset(range(1, len(rules or []) + 1))
    return [L for L in (found or {}).get('close') or [] if named(L, rules, every) is None]


def _end_pages(pages: list[Any]) -> list[int]:
    """The first and last page of each range: [[5, 9], [30, 31]], or [5, 9] for one range (lib/samewords.py)."""
    return [p for part in pages for p in (part if isinstance(part, list) else [part])]


def possible_heads(found, repeated, band_rules):
    """The lines still read that may be running heads (#227, 199d Gap 2): find()'s 'maybe', and on a scan the pages the digest's
    repeated_lines call unclear and the first and last page of each of their ranges (pages between may not show the line), while
    their first or last line is still read. Not the pages where the line is the section's title, nor a line another item or a
    hiding rule's own result already names. repeated: the digest's, only when it holds whole lines."""
    on = (found or {}).get('read_edges') or {}
    lines = {(L['page'], L['zone']): L for L in (found or {}).get('maybe') or []}
    repeated = [r for r in repeated or [] if not r.get('one_page')]  # report.py lists those by themselves
    for r in repeated:
        text = r.get('line') or r['pattern']  # a line that audit.py grouped by its heading has no `line`
        ends = (
            [] if LABEL.match(clean(text) + ' 1') else _end_pages(r.get('pages') or [])
        )  # "Chapter" + 1: a chapter's label
        for p in (r.get('unclear') or []) + ends:
            if any(a <= p <= b for a, b in on.get(r['position']) or []):
                lines.setdefault((p, r['position']), {'page': p, 'zone': r['position'], 'text': text[:80]})
    told = {(p, r['position']) for r in repeated for p in r.get('title_on') or []}
    told |= {
        (x['page'], b.get('band'))
        for b in band_rules or []
        for k in ('left', 'outside', 'titles', 'still_read')
        for x in b.get(k) or []
    }
    told |= {(L['page'], L['zone']) for k in ('heads', 'close') for L in (found or {}).get(k) or []}
    return [lines[k] for k in sorted(set(lines) - told)]


def first_pages(ps, cite):
    """ "PDF 55 (printed 41), PDF 151 and 1 more page": the first pages and a count."""
    ps = sorted(set(ps))
    shown = ', '.join(cite(p) for p in ps[:SHOWN])
    more = len(ps) - SHOWN
    return shown + (f' and {more} more page{"" if more == 1 else "s"}' if more > 0 else '')


PREFIXES = (
    "Pages with text a screen reader can't reach: ",
    'Running heads still read aloud near the top or bottom of the page: ',
    'Structure to check: ',
    'Running heads still read aloud although a hiding rule names them: ',
    'Numbered equations on at least ',
    'Paragraphs that open with a large first letter: ',
    'Endnotes built from their printed lines: ',
    'Notes marked * on ',
    'Possible running heads still read aloud: ',
    'Pages that use a math font: ',
)


ENTRY = re.compile(
    r'^(.*?[^\W\d_]{2}.*?)[\s./|]*?(?:(\d{1,4})|(?<=[\s.])([ivxl]{1,7}))$'
)  # words, dot leaders, then the page number
RUNS_ON = 50  # a printed page number may pass the PDF's page count by this much
COUNTED = re.compile(
    r'\b(?:vols?\.?|volumes?|nos?\.)\s*\S+$', re.I
)  # "Volume 2", "Vol. 3", "No. 1": the number belongs to the word before it (#227)
MAYBE = re.compile(
    r'\b(?:parts?|chapters?|chaps?\.?|books?|numbers?|no|plates?|fig(?:ure)?s?\.?|tables?|maps?|sections?|acts?|phases?|series)\s+\S+$',
    re.I,
)  # "Part 2", but also "Reading the Map 88"
AS_DIGITS = str.maketrans('lIOo', '1100')


def entry_page(text, npages):
    """The page number a printed contents line ends with, as (0, roman) or (1, arabic) so that the front matter sorts first, or None
    when the line is no entry: no words before the number, only a chapter label ("Chapter 3"), the "Contents" heading or running
    head, a number after "Volume", "Vol." or "No.", or a number no page of the book can carry (a year). An l, I or O beside a digit
    in the last word is read as 1 or 0 ("l2", "1O4")."""
    t = re.sub(r'\s+', ' ', text or '').strip()
    if COUNTED.search(t):
        return None
    m = re.search(r'(?<![^\s.])[\dlIOo]*\d[\dlIOo]*$', t)
    if m:
        t = t[: m.start()] + m[0].translate(AS_DIGITS)
    m = None if LABEL.match(clean(t)) or re.match(r'^\W*contents\b', t, re.I) else ENTRY.match(t)
    if not m:
        return None
    if m[3]:
        return (0, value(m[3])[1])
    return (1, int(m[2])) if 0 < int(m[2]) <= npages + RUNS_ON else None


def _out_of_order(every, i):
    """Whether page number i of the contents ([(number, may belong to the word before it)], in reading order) breaks the rising order of the
    nearest sure ones before and after it. Where those two fall, another list starts between them, and one that fits is enough."""
    e = every[i][0]
    before = next((x for x, maybe in reversed(every[:i]) if not maybe), None)
    after = next((x for x, maybe in every[i + 1 :] if not maybe), None)
    low, high = before is not None and e < before, after is not None and e > after
    return (low and high) if before is not None and after is not None and before > after else (low or high)


def crowded(chars, npages):
    """Contents items (TOCI) that appear to hold several entries (#227, 181c): [{'page', 'entries'}], one per item, in reading order
    of the pages. chars: (item, page, character) for every character an item holds, the nearest one when items stand inside items.
    An item's printed lines are read top to bottom, and it is listed when at least two of its entry lines have page numbers in
    rising order (or equal): two are enough, also when another of its lines breaks the order (9, 3, 12). 'entries' is the longest
    such run. A number after a word such as "Part" or "Map" can be the page or belong to the word: it is left out when it breaks the order
    of the page numbers around it (_out_of_order). A long title over two lines whose first line happens to end in another small number is
    listed too; an item whose page numbers were recognized as letters is missed. It is an aid for a person, never proof."""
    items = {}
    for it, p, c in chars:
        if c['text'].strip():
            items.setdefault(it, []).append((p, c))
    out, read = [], []
    for cs in items.values():
        lines = []  # [page, top, bottom, chars]
        for p, c in sorted(cs, key=lambda z: (z[0], z[1]['top'], z[1]['x0'])):
            L = lines[-1] if lines else None
            if L and L[0] == p and min(L[2], c['bottom']) - max(L[1], c['top']) > 0.4 * (c['bottom'] - c['top']):
                L[3].append(c)
                L[2] = max(L[2], c['bottom'])
            else:
                lines.append([p, c['top'], c['bottom'], [c]])
        words = [gaptext.gap_text(sorted(L[3], key=lambda c: c['x0'])) for L in lines]
        read.append((lines[0][0], [(e, bool(MAYBE.search(t.strip()))) for t in words if (e := entry_page(t, npages))]))
    every = [x for _, xs in read for x in xs]
    n = 0
    for page, xs in read:
        at = [e for i, (e, maybe) in enumerate(xs, n) if not (maybe and _out_of_order(every, i))]
        run = []
        n += len(xs)
        for i, e in enumerate(at):
            run.append(1 + max((run[j] for j in range(i) if at[j] <= e), default=0))
        if max(run, default=0) > 1:
            out.append({'page': page, 'entries': max(run)})
    return sorted(out, key=lambda x: x['page'])


OPENS_CONTENTS = re.compile(r'^\W*(?:the\s+)?(?:table\s+of\s+)?contents\b', re.I)


def contents_said(found, deferrals, what='contents'):
    """{number of an AI deferral (from 0): the contents pages the check found that it names too}. what: 'contents', the pages with no
    contents tags, or 'items', the pages where items appear to hold several entries (crowded()). deferrals: the work order's as it
    was applied, so one a person took out no longer counts. The deferral is under "Headings and Contents", opens with the contents
    pages and names the page; each page goes to the first that does."""
    return _said(
        found,
        deferrals,
        what,
        lambda d: d.get('topic') == 'Headings and Contents' and OPENS_CONTENTS.match(str(d.get('what') or '')),
    )


ELSE = re.compile(
    r'garbl|recogni|wrong|incorrect|error|misread|unread|\bOCR|scann?|broken|missing|language|heading|order\b|jumbl|interleav|column|\blinks?\b|linked|'
    r'hyperlink|hidden|decorat|cover|illustration|figure|\bmaps?\b|\btables\b|chart|exhibit|outline|bookmark|page labels?|match|differ|mismatch|offset|'
    r'printed (?:page|number)|page range|do(?:es)? not (?:cover|exist)|need checking|\balt\b|spoken|'
    r'unclear|legib|off by|not reliable|cut off|truncat|crop|duplicat|repeat|absent|omit|sequence|correspond|inconsisten|blank|\bimage|photo|rotat|sideways|'
    r'footnote|diacrit|accent|typo|spell|hierarch|nest|sub-?entr|\blevels?\b|edition|click|point to|dedicat|\bH[1-6]\b|Hawaiian|opener|no tagged text',
    re.I,
)


def _cited(d):
    """Every page an AI deferral names, its range included; an empty set when the range can't be read."""
    ps = {p for p in d.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)}
    pr = d.get('page_range')
    if pr is None or pr == []:
        return ps
    if not (
        isinstance(pr, list)
        and len(pr) == 2
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pr)
        and 0 < pr[0] <= pr[1] < pr[0] + 5000
    ):
        return set()
    return ps | set(range(pr[0], pr[1] + 1))


def built_said(found, deferrals):
    """{number of an AI deferral (from 0): the contents pages it names that apply.py has since built from their printed lines
    (verify.py's 'built')}, for the deferrals contents_said() looks at. Two deferrals can name one page: the sentence is true of both."""
    built = {x['page'] for x in (found or {}).get('built') or []}
    return {
        i: sorted(ps)
        for i, d in enumerate(deferrals or [])
        if built
        and isinstance(d, dict)
        and d.get('topic') == 'Headings and Contents'
        and OPENS_CONTENTS.match(str(d.get('what') or ''))
        and (ps := _cited(d) & built)
    }


def answered(found, deferrals, log=None):
    """The numbers (from 0) of the AI deferrals the pipeline answers in full: listed in the AI's own words, and not counted.
    The built contents pages (#227, 191r's C7): only when every page it names was built, every item on those pages has a page number that
    could be read, none appears to hold several entries, verify.py found no problem, and its text raises nothing else (ELSE). With apply.py's
    log (212b L4), also one about large first letters that were all joined to their paragraphs, and one about running heads whose every page
    the pipeline's own rows list. Any doubt keeps it counting."""
    by = {x['page']: x for x in (found or {}).get('built') or []}
    many = {x['page'] for x in (found or {}).get('items') or []}
    done = {
        i
        for i in built_said(found, deferrals)
        if (ps := _cited(deferrals[i])) <= set(by)
        and not ps & many
        and not any(by[p]['no_page'] or by[p]['problems'] or not by[p]['items'] for p in ps)
        and not ELSE.search(f'{deferrals[i].get("what") or ""} {deferrals[i].get("why") or ""}')
    }
    return (
        done
        | {i for i, (_ps, full) in letters_said(deferrals, log).items() if full}
        | heads_said(found, deferrals, log)
    )


LETTERS = re.compile(
    r'\b(?:(?:large|big|enlarged|decorat\w+|ornament\w*)\s+){1,2}(?:(?:first|initial|opening)\s+(?:letters?|capitals?)|initials?\b|capitals?\b)|\bdrop[\s-]?(?:caps?|capitals?|letters?|initials?)\b',
    re.I,
)
SPLIT_OFF = re.compile(
    r'\bseparate\w*|\bsplit|\bdetach|\bapart\b|\btwo pieces\b|\b(?:their|its) own (?:tag|paragraph)', re.I
)
TITLE = re.compile(r'\btitles?\b|\blabels?\b|\bcaptions?\b|punctuat|quotation', re.I)


def letters_said(deferrals, log):
    """{number of an AI deferral (from 0): (the pages it names where apply.py has since joined the large first letter to its paragraph,
    whether that answers all of it)}, for the deferrals about large first letters read apart from their word. All of it: every page it names
    has such a letter, none was left apart there, and its text raises nothing else."""
    x = (log or {}).get('drop_caps') or {}
    moved, left = ({y['page'] for y in x.get(k) or []} for k in ('moved', 'left'))
    out = {}
    for i, d in enumerate(deferrals or []) if moved else ():
        if not isinstance(d, dict):
            continue
        what, text = str(d.get('what') or ''), f'{d.get("what") or ""} {d.get("why") or ""}'
        if not (LETTERS.search(what) and SPLIT_OFF.search(text) and (ps := _cited(d)) & moved):
            continue
        rest = LETTERS.sub(' ', text)
        out[i] = sorted(ps & moved), ps <= moved and not ps & left and not ELSE.search(rest) and not TITLE.search(rest)
    return out


HEADS = re.compile(r'\brunning (?:heads?|headers?|titles?)\b', re.I)
PAGE_NO = re.compile(r'\bpage num(?:ber|eral)s?\b|\bfolios?\b', re.I)
AT_END = re.compile(r'^\W*(?:\d{1,4}|[ivxlc]{1,7})(?=\W|$)|(?:^|\W)(?:\d{1,4}|[ivxlc]{1,7})\W*$', re.I)
# the question the pipeline's rows ask too: a running head, or the page's own heading or title?
SAME_ASKED = re.compile(
    r'\b(?:real|actual|true|genuine|own)\s+(?:\w+\s+)?(?:headings?|titles?)\b|\bunclear\b|\brepeat(?:s|ed)?\b|\bnot hidden\b|\bthe scan reads (?:them|it) differently\b',
    re.I,
)


def heads_said(found, deferrals, log):
    """The numbers (from 0) of the AI deferrals about running heads left visible whose every page a row of the pipeline's own lists for the
    same check: a hiding rule's lines outside its pages, or running heads or possible ones still read aloud. When it mentions page numbers too,
    the line listed on each page must carry one, or the page be in the row for page numbers. Any other problem in its text keeps it counting."""
    rows_ = [r for r in (log or {}).get('deferred') or [] if isinstance(r, dict)]
    listed = {
        p
        for r in rows_
        if r.get('off_range') or r.get('structure_rule') in ('heads', 'possible_heads')
        for p in r.get('pages') or []
    }
    if not listed:
        return set()
    lines = (
        [x for b in (log or {}).get('band_rules') or [] for x in b.get('outside') or []]
        + ((found or {}).get('maybe') or [])
        + ((found or {}).get('heads') or [])
    )
    numbered = {x['page'] for x in lines if AT_END.search(str(x.get('text') or ''))} | {
        p for r in rows_ if r.get('page_numbers') for p in r.get('pages') or []
    }
    out = set()
    for i, d in enumerate(deferrals or []):
        if not isinstance(d, dict) or d.get('topic') != 'Page Furniture' or not HEADS.search(str(d.get('what') or '')):
            continue
        text, ps = f'{d.get("what") or ""} {d.get("why") or ""}', _cited(d)
        if (
            ps
            and ps <= listed
            and (not PAGE_NO.search(text) or ps <= numbered)
            and not re.search(r'\bfoot|\bfeet\b', text, re.I)
            and not ELSE.search(SAME_ASKED.sub(' ', text))
        ):
            out.add(i)
    return out


SECTIONS = {
    'bib': (
        re.compile(r'\breferences?\b|\bbibliograph|\b(?:works|literature|sources) cited\b', re.I),
        ('bibliography entry', 'bibliography entries'),
    ),
    'index': (re.compile(r'\bindex(?:es)?\b', re.I), ('index entry', 'index entries')),
}


def sections_said(deferrals, log):
    """{number of an AI deferral (from 0): [(kind, entries, pages)]} for the deferrals about how a bibliography or an index is tagged, on pages
    whose entries apply.py has since built from their printed lines: the entries that got their tag, not the printed ones. A section built
    and then refused is left out: it has no tags. The deferral still counts: it can ask for more than the tags."""
    bm = (log or {}).get('backmatter') or {}
    out = {}
    key = lambda s: (s['kind'], s.get('heading'), s['pages'][0])  # two lists can start on one page
    tags = (
        None if 'sections' not in bm else {key(s): s['entries'] for s in bm['sections'] if s.get('pages')}
    )  # None: a record without them

    def tagged(x):  # an index's entries have no tag each: the ones built that stand in it
        n = x['entries'] - (x.get('not_tagged') or 0)
        return n if tags is None else 0 if key(x) not in tags else tags[key(x)] if x['kind'] == 'bib' else n

    built = [{**x, 'entries': tagged(x)} for x in bm.get('rebuilt') or [] if x.get('entries') and x.get('pages')]
    built = [x for x in built if x['entries'] > 0]
    for i, d in enumerate(deferrals or []) if built else ():
        if not isinstance(d, dict) or d.get('topic') not in ('Tables and Lists', 'Tags and Structure'):
            continue
        ps = _cited(d)
        for kind, (named, _names) in SECTIONS.items():
            on = [x for x in built if x['kind'] == kind and ps & set(range(x['pages'][0], x['pages'][1] + 1))]
            if on and named.search(str(d.get('what') or '')):
                out.setdefault(i, []).append(
                    (
                        kind,
                        sum(x['entries'] for x in on),
                        sorted({p for x in on for p in range(x['pages'][0], x['pages'][1] + 1)}),
                    )
                )
    return out


NOTES_SAID = re.compile(r'\b(?:end\s?)?notes?\b', re.I)
NOTES_HOW = re.compile(r'\blists?\b|\bitems?\b|\bsplit\b|\bpieces?\b', re.I)


def notes_on(built):
    """The pages the built endnotes stand on: from the first a note starts on to the last (the AI's range can begin pages before
    them), or for the notes at the chapters' ends each section's own pages. built: verify.py's 'notes_built' or 'note_lines'."""
    if built.get('on'):
        return built['on']
    ps = built.get('tag_pages') or built['pages']
    return list(range(min(ps), max(ps) + 1))


def notes_built(found):
    """verify.py's 'notes_built' in its parts: the pages the AI named, and the chapters' ends outside them ('at_chapters')."""
    x = (found or {}).get('notes_built') or {}
    return [y for y in (x, x.get('at_chapters')) if y and y.get('notes')]


def notes_said(found, deferrals):
    """The numbers (from 0) of the AI deferrals about how the endnotes are tagged, on pages whose notes apply.py has since built
    from their printed lines (verify.py's 'notes_built', #227). The deferral still counts: it can ask for more than the tags."""

    def about(d, x):
        what = str(d.get('what') or '')
        return bool(
            NOTES_SAID.search(what)
            and NOTES_HOW.search(
                what + (f' {d.get("why") or ""}' if x.get('chapters') else '')
            )  # their pages are known one by one
            and _cited(d) & set(notes_on(x))
        )

    return [
        i
        for i, d in enumerate(deferrals or [])
        if isinstance(d, dict) and d.get('topic') != 'OCR and Text' and any(about(d, x) for x in notes_built(found))
    ]


FIGURE = re.compile(r'\b(?:figures?|pictures?|images?|illustrations?|photo(?:graph)?s?|maps?|plates?|alt text)\b', re.I)


GLYPHS = re.compile(r'\b(?:tiny|inline|glyphs?)\b|\bin(?:side)? (?:the )?(?:running )?text\b', re.I)


def figures_deferred(deferrals, glyph_pages=()):
    """(the pages whose figures the AI deferred to a person, whether it deferred the tiny images inside lines of text). A page is one
    named in a deferral about figures (its topic; in a run made before the topics, its words). The tiny images are deferred together,
    so a deferral about them that names one of their pages (glyph_pages) stands for them all."""
    ds = [(f'{d.get("what") or ""} {d.get("why") or ""}', d) for d in deferrals or [] if isinstance(d, dict)]
    ds = [
        (said, _cited(d))
        for said, d in ds
        if (d['topic'] == 'Figures and Alt Text' if d.get('topic') else FIGURE.search(said))
    ]
    tiny = set(glyph_pages)
    return {p for _, ps in ds for p in ps}, any(GLYPHS.search(said) and ps & tiny for said, ps in ds)


MATH = re.compile(r'\b(?:equations?|formula(?:s|e)?|math(?:s|ematics|ematical)?)\b', re.I)


def _on_math(d):
    return MATH.search(f'{d.get("what") or ""} {d.get("why") or ""}')


def equations_said(found, deferrals):
    """The same for the pages with numbered equations (lib/equations.py): the deferral mentions equations, formulas or math, in what
    it leaves or why, and names the page."""
    return _said(found, deferrals, 'equations', _on_math)


def math_font_said(found, deferrals):
    """The same for the other pages that use a math font (math_fonts())."""
    return _said({'math_fonts': math_fonts(found)}, deferrals, 'math_fonts', _on_math)


def math_said(found, deferrals):
    """Both together, for rows(): the pages an AI deferral about math names have its row already."""
    a, b = equations_said(found, deferrals), math_font_said(found, deferrals)
    return {i: sorted({*a.get(i, []), *b.get(i, [])}) for i in {*a, *b}}


def math_fonts(found):
    """[page] that use a math font (verify.py) and hold no numbered equation, which has a row of its own (#227)."""
    found = found or {}
    own = {x['page'] for x in found.get('equations') or []}
    return [p for p in found.get('math_fonts') or [] if p not in own]


COLUMNS = re.compile(r'\bcolumns?\b|\breading order\b|\bread (?:straight )?across\b', re.I)


def columns_said(found, deferrals):
    """{number of an AI deferral (from 0): (the pages in columns read in column order among those it names, all it names)}, for the
    deferrals about the reading order (#227): the AI reads the book before the changes, and verify.py's 'column_order' is the finished
    PDF. Only when the order is in doubt on none of the pages named, so that the sentence is true of all of them."""
    x = (found or {}).get('column_order') or {}
    good, doubt = set(x.get('in_order') or []), set(x.get('in_doubt') or [])
    return {
        i: (sorted(ps & good), sorted(ps))
        for i, d in enumerate(deferrals or [])
        if good
        and isinstance(d, dict)
        and d.get('topic') == 'Reading Order'
        and COLUMNS.search(str(d.get('what') or ''))
        and (ps := _cited(d)) & good
        and not ps & doubt
    }


def _said(found, deferrals, what, same):
    """{number of an AI deferral: the found pages it names}, for the deferrals `same` accepts; each page goes to the first."""
    out, left = {}, {x['page'] if isinstance(x, dict) else x for x in (found or {}).get(what) or []}
    for i, d in enumerate(deferrals or []):
        if not isinstance(d, dict) or not same(d):
            continue
        pr = d.get('page_range')
        ps = set(p for p in d.get('pages') or [] if isinstance(p, int))
        if isinstance(pr, list) and len(pr) == 2 and all(isinstance(p, int) for p in pr):
            ps |= {p for p in left if pr[0] <= p <= pr[1]}
        if left & ps:
            out[i] = sorted(left & ps)
            left -= ps
    return out


# not text tagged wrongly ("is not tagged as a heading", "with its language"), nor alternative text
NO_TEXT = re.compile(
    r'\b(?:no|without)\s+(?:any\s+)?tagged\s+text\b|\b(?:no\s+text\s+(?:is|was|has\s+been)|(?<!alternative )(?<!alt )text\s+(?:is|was)\s+not)\s+tagged\b'
    r'(?!\s+(?:as|with|for|correctly|in(?!\s+(?:the|these|this)\s+pages?\b))\b)',
    re.I,
)
SAYS = {
    'loose': ('has text that no tag holds', 'have text that no tag holds'),
    'Figure': ('holds a picture and no tagged text', 'hold a picture and no tagged text'),
    'Formula': ('holds a formula and no tagged text', 'hold a formula and no tagged text'),
    'Table': ('holds a table and no tagged text', 'hold a table and no tagged text'),
    'held': ('has something printed on it but no tagged text', 'have something printed on them but no tagged text'),
    'ink': ('has something printed on it that no tag holds', 'have something printed on them that no tag holds'),
}


def _and(xs):
    return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


def _pdfs(ps):
    """ "PDF 3, PDF 7 and PDF 9–12": the pages a note names, at most SHOWN places."""
    at = [f'PDF {a}' if a == b else f'PDF {a}–{b}' for a, b in _ranges(ps)]
    return _and(at if len(at) <= SHOWN else at[:SHOWN] + [f'{len(at) - SHOWN} more'])


def page_notes(found, deferrals, labels=None, log=None):
    """{number of an AI deferral (from 0): what the pipeline found on its pages}, for the deferrals that say pages have no tagged
    text, for those about contents pages that were built from their printed lines since, or where items appear to hold several entries,
    for those about endnotes built the same way, for those about math on pages with numbered equations or a math font, and for those about the reading
    order of pages in columns that are read in column order (#227). The AI's words stay as written
    and the deferral still counts, unless the built pages answer all of it (answered()): a page that looks blank to a check can hold
    print too faint for it. labels: {page: its printed
    number}: the AI sometimes gives a page's printed number for its place in the PDF, which is said only when exactly one other page
    carries that number and holds no tagged text. log: apply.py's, with the pipeline's own rows in 'deferred': the sentences about large
    first letters, running heads, bibliographies and indexes (212b L4). {} for a record made before these were kept."""
    said = {}
    for i, ps in contents_said(found, deferrals, 'items').items():
        k = sum(x['page'] in ps for x in found['items'])
        said[i] = (
            f"The pipeline's check also found {k} contents {'entry that appears' if k == 1 else 'entries that appear'} to hold several entries, on {_pdfs(ps)}."
        )
    full, by = answered(found, deferrals), {x['page']: x for x in (found or {}).get('built') or []}
    for i, ps in built_said(found, deferrals).items():
        k, odd = sum(by[p].get('entries', by[p]['items']) for p in ps), [p for p in ps if by[p]['problems']]
        said[i] = (
            f'The pipeline has since tagged {_pdfs(ps)} as a table of contents, with {k} {"entry" if k == 1 else "entries"} built from the printed lines.'
            + (f' Its check could not confirm every entry on {_pdfs(odd)}.' if odd else '')
            + (' This answers the item, so it is listed here and not counted.' if i in full else '')
            + (f' {said[i]}' if i in said else '')
        )
    for i in notes_said(found, deferrals):
        x = next((x for x in notes_built(found) if _cited(deferrals[i]) & set(notes_on(x))), None)
        on, k = notes_on(x), x.get('chapters')
        if k:  # the chapters between them are not named: only this item's own pages are
            ps = sorted(_cited(deferrals[i]) & set(on))
            now = (
                f'The pipeline has since tagged {x["notes"]} {"note" if x["notes"] == 1 else "notes"} at the {"end of 1 chapter" if k == 1 else f"ends of {k} chapters"}, '
                f'built from the printed lines. Of the pages this item names, they stand on {_pdfs(ps)}.'
            )
        else:
            now = f'The pipeline has since tagged {x["notes"]} notes on {_pdfs(on)}, built from the printed lines.'
        said[i] = (said[i] + ' ' if i in said else '') + now
    for i, ps in equations_said(found, deferrals).items():
        said[i] = (
            said[i] + ' ' if i in said else ''
        ) + f"The pipeline's check also found numbered equations on {_pdfs(ps)}."
    for i, ps in math_font_said(found, deferrals).items():
        said[i] = (
            said[i] + ' ' if i in said else ''
        ) + f"The pipeline's check {'also ' if i not in said else ''}found a math font on {_pdfs(ps)}."
    for i, (ps, named) in columns_said(found, deferrals).items():
        on = 'this page' if len(named) == 1 else 'these pages' if ps == named else f'{len(ps)} of these pages'
        said[i] = (said[i] + ' ' if i in said else '') + (
            f"In the finished PDF, the pipeline's check found {on} printed in columns and read down one column, then the next"
            + ('.' if ps == named else ', and found no columns on the others.')
        )
    also = collections.defaultdict(list)
    for i, (ps, whole) in letters_said(deferrals, log).items():
        also[i].append(
            f'The pipeline has since joined the large first letter to its paragraph on {_pdfs(ps)}.'
            + (' This answers the item, so it is listed here and not counted.' if whole else '')
        )
    for i in heads_said(found, deferrals, log):
        also[i].append(
            f"The pipeline's own check lists {'this page' if len(_cited(deferrals[i])) == 1 else 'these pages'} too and asks for the same decision, "
            'so this item is listed here and not counted.'
        )
    for i, xs in sections_said(deferrals, log).items():
        also[i] += [
            f'The pipeline has since tagged {n:,} {SECTIONS[kind][1][n != 1]} on {_pdfs(ps)}, built from the printed lines.'
            for kind, n, ps in xs
        ]
    for i, d in enumerate(
        deferrals or []
    ):  # a rule that hides text, which the item names and the pipeline could not carry out
        if isinstance(d, dict) and (left := notapplied.rule_note(f'{d.get("what")}. {d.get("why") or ""}', log, _pdfs)):
            also[i].append(left)
    for i, xs in also.items():
        said[i] = ' '.join(([said[i]] if i in said else []) + xs)
    states = (found or {}).get('page_state') or {}
    at = {p: s for s, ps in states.items() if s != 'text' for p in ps}

    def state(p):
        return at.get(p) or ('text' if any(a <= p <= b for a, b in states.get('text') or []) else None)

    printed = collections.defaultdict(list)
    for p, l in (labels or {}).items():
        printed[str(l)].append(int(p))
    out = said
    for i, d in enumerate(deferrals or []) if states else ():
        if not isinstance(d, dict) or not NO_TEXT.search(str(d.get('what') or '')):
            continue
        ps = {p for p in d.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)}
        pr = d.get('page_range')
        if isinstance(pr, list) and len(pr) == 2 and all(isinstance(p, int) for p in pr):
            ps |= {p for p in range(pr[0], min(pr[1], pr[0] + 5000) + 1) if state(p)}
        by, swapped = collections.defaultdict(list), collections.defaultdict(list)
        for p in sorted(ps):
            s = state(p)
            by[s].append(p)
            other = [q for q in printed[str(p)] if q != p] if s == 'text' else []
            if len(other) == 1 and state(other[0]) not in (None, 'text'):
                swapped[state(other[0])].append((p, other[0]))
        for s, xs in swapped.items():
            told = {q for _p, q in xs}
            by[s] = [p for p in by[s] if p not in told]  # said once, beside the printed number
        say = []
        if by['blank']:
            it = 'it is' if len(by['blank']) == 1 else 'they are'
            on = ('this page' if len(ps) == 1 else 'these pages') if len(by['blank']) == len(ps) else _pdfs(by['blank'])
            say.append(f"The pipeline's check found almost no ink on {on}, so {it} probably blank.")
        if by['text']:
            say.append(f'{_pdfs(by["text"])} {"has" if len(by["text"]) == 1 else "have"} tagged text.')
        for s in STATES:
            if s not in swapped:
                continue
            ns, qs = [str(p) for p, _q in swapped[s]], [q for _p, q in swapped[s]]
            one = len(qs) == 1
            tail = (
                ('is' if one else 'are') + ' probably blank'
                if s == 'blank'
                else ('has' if one else 'have') + ' only text that is hidden from screen readers'
                if s == 'hidden'
                else SAYS[s][0 if one else 1]
            )
            say.append(
                f'The page{"" if one else "s"} printed {_and(ns)} {"is" if one else "are"} {_and([f"PDF {q}" for q in qs])}, which {tail}.'
            )
        for s in SAYS:
            if by[s]:
                say.append(f'{_pdfs(by[s])} {SAYS[s][0 if len(by[s]) == 1 else 1]}.')
        if by['hidden']:
            say.append(f'The only text on {_pdfs(by["hidden"])} is hidden from screen readers.')
        if say:
            out[i] = (
                ' '.join(say) if by['blank'] else "The pipeline's check: " + re.sub('^The ', 'the ', ' '.join(say))
            ) + (f' {said[i]}' if i in said else '')
    return out


def _listed(line, band_rules, key):
    """A band rule's result already lists this line: 'outside', on a page the rule leaves out (apply.py off_range()), or 'titles',
    kept as the section's title. Both texts may be cut."""
    t = re.sub(r'\s+', '', line['text'])
    for b in band_rules or []:
        if b.get('band') != line['zone']:
            continue
        for x in b.get(key) or []:
            s = re.sub(r'\s+', '', x['text']).rstrip('…')
            if x['page'] == line['page'] and s and (s.startswith(t) or t.startswith(s)):
                return True
    return False


def reference_pages(sections, backmatter):
    """The contents, notes, index and bibliography pages, from the work order's 'sections' and apply.py's 'backmatter': a star
    there is an entry's, not a note's. index_from has no end, so it counts for the page it names and the sections for the rest."""
    s, out = sections or {}, set()
    spans_ = [s.get('notes_pages')] + [x.get('pages') for x in (backmatter or {}).get('sections') or []]
    for r in spans_:
        if isinstance(r, list) and len(r) == 2 and all(isinstance(p, int) for p in r):
            out |= set(range(r[0], r[1] + 1))
    out |= {p for p in s.get('toc_pages') or [] if isinstance(p, int)}
    return out | ({s['index_from']} if isinstance(s.get('index_from'), int) else set())


def rows(
    found,
    rules,
    band_rules,
    cite,
    cite_range,
    counted_any=frozenset(),
    said=None,
    items_said=None,
    math_said=None,
    drop_caps=None,
    apart_from=frozenset(),
    possible=(),
    untagged=(),
):
    """The counted items for report.py: one for unreachable text, one for running heads no band rule names, one for lines that may be
    running heads (possible: possible_heads()), one for pages with
    numbered equations, one for the other pages that use a math font, one for large first letters (drop_caps: apply.py's own list of them), one for what is left of the endnotes
    built from their printed lines, one for notes marked * (apart_from: contents, notes, index and bibliography pages, where a star
    is no such note), one "Structure to check" for bibliography entries without a tag (untagged: apply.py's 'untagged_entries'; one on a page
    already named for having no entry tag at all isn't named again), contents, contents items that hold several entries, notes, back matter and
    chapter labels. Running heads a band rule names go to that rule's result:
    returned apart as {rule number: [lines]}, never counted twice. counted_any: the numbers of rules without a top or bottom
    band that already have a counted "was not hidden" item; a running head one of them names is counted there, not again
    (135c). A line a band rule's result lists as standing outside the rule's pages ('outside', #227) is counted by apply.py's own
    item, or is probably the section's title, so it isn't counted here either; nor is a title a rule kept ('titles'). said and items_said: contents_said() for the two
    contents checks, and math_said: math_said(), whose pages are the AI's row, not counted twice. cite(page) and cite_range(a, b) write pages for staff."""
    out, by_rule = [], collections.defaultdict(list)
    ai_says, ai_items, ai_math = ({p for ps in (x or {}).values() for p in ps} for x in (said, items_said, math_said))
    contents = [p for p in found.get('contents') or [] if p not in ai_says]
    items = [x['page'] for x in found.get('items') or [] if x['page'] not in ai_items]
    if found.get('unreachable'):
        ps = found['unreachable']
        out.append(
            {
                'what': PREFIXES[0] + first_pages(ps, cite),
                'pages': sorted(ps),
                'structure_rule': 'unreachable',
                'why': 'printed on the page, but no tag holds it, so it is never read. Tag the text, or mark it as decoration',
            }
        )
    left = {(x['page'], re.sub(r'\s+', '', x['text'])) for b in band_rules or [] for x in b.get('left') or []}
    any_all = frozenset(i + 1 for i, r in enumerate(rules or []) if (r.get('band') or 'any') == 'any')
    alone, by_any = [], collections.defaultdict(list)
    text = {id(L) for L in close(found, rules)}
    for L in (found.get('heads') or []) + [
        L for L in found.get('close') or [] if id(L) not in text
    ]:  # a hiding rule says it is a foot
        if _listed(L, band_rules, 'titles'):
            continue  # #227: kept on purpose, and named under its rule
        n = named(L, rules) or named(L, rules, any_all)
        if n in counted_any:
            continue  # the rule's own "was not hidden" item counts it
        if n is None:  # #227: apply.py's own item names the lines outside a rule's pages
            if not _listed(L, band_rules, 'outside'):
                alone.append(L)
        elif n in any_all:
            by_any[n].append(L)  # 140r L1: a rule with no band names it, and has no item of its own
        elif (L['page'], re.sub(r'\s+', '', L['text'])) not in left:
            by_rule[n].append(L)  # the rule's own result counts it
    if alone:
        ps = sorted({L['page'] for L in alone})
        first = alone[0]['text']
        out.append(
            {
                'what': PREFIXES[1]
                + f'"{first}" on {cite(alone[0]["page"])}'
                + (f' and {len(ps) - 1} more page{"" if len(ps) == 2 else "s"}' if len(ps) > 1 else ''),
                'pages': ps,
                'structure_rule': 'heads',
                'why': 'no hiding rule names these lines, so a screen reader reads them on every page. Mark them as decoration',
            }
        )
    for n, Ls in sorted(by_any.items()):  # 140r L1: counted once, in words true for the case
        ps = sorted({L['page'] for L in Ls})
        lbl = topics.staff_label(rules[n - 1].get('label')) or 'text rule'
        out.append(
            {
                'what': PREFIXES[3] + f'rule {n} ("{lbl}") on {first_pages(ps, cite)}',
                'pages': ps,
                'structure_rule': 'heads',
                'why': f'rule {n} names these lines, but they were not hidden on these pages, so a screen reader reads them. '
                'Check them on the page and mark them as decoration',
            }
        )
    said_any = {
        (L['page'], L['zone']) for n in counted_any for L in possible if named(L, rules, any_all) == n
    }  # the rule's own item counts it
    possible = [L for L in possible if (L['page'], L['zone']) not in said_any]
    if possible:
        ps = sorted({L['page'] for L in possible})
        one = len(possible) == 1
        out.append(
            {
                'what': PREFIXES[8]
                + f'"{possible[0]["text"]}" on {cite(possible[0]["page"])}'
                + (f' and {len(ps) - 1} more page{"" if len(ps) == 2 else "s"}' if len(ps) > 1 else ''),
                'pages': ps,
                'structure_rule': 'possible_heads',
                'why': f"{'this line stands' if one else 'these lines stand'} where a running head stands, and {'it carries' if one else 'each carries'} the page's number or the words of a running head "
                f"nearby, but {'it' if one else 'each'} can also be a section's own title. Mark it as decoration only if it is a running head",
            }
        )
    math = sorted({x['page'] for x in found.get('equations') or []} - ai_math)
    if math:
        out.append(
            {
                'what': PREFIXES[4] + f'{len(math)} page{"" if len(math) == 1 else "s"}: {first_pages(math, cite)}',
                'pages': math,
                'structure_rule': 'equations',
                'why': 'math goes to a person: each equation requires a description written by a person. Equations without a number at the '
                'right are not found by this check',
            }
        )
    fonts = [p for p in math_fonts(found) if p not in ai_math]
    if fonts:
        out.append(
            {
                'what': PREFIXES[9] + f'{len(fonts)} ({first_pages(fonts, cite)})',
                'pages': fonts,
                'structure_rule': 'math_fonts',
                'why': 'a font made for math usually means formulas, and each formula requires a description written by a person. A page can also use one '
                'for a single sign or a bullet, which requires none. Scanned pages have no fonts, so this check does not cover them',
            }
        )
    moved, apart = ((drop_caps or {}).get(k) or [] for k in ('moved', 'left'))
    if moved or apart:
        ps = sorted({x['page'] for x in moved + apart})
        why = 'the letter stood in a tag of its own'
        if moved:
            why += (
                ' and was moved to the front of its paragraph. A screen reader can still say it apart from the rest of the word, '
                'so listen to these paragraphs'
            )
        if apart:
            on = first_pages(sorted({x['page'] for x in apart}), cite)
            why += f'. It was left there on {on} ({"; ".join(dict.fromkeys(x["why"] for x in apart))}): join it to its paragraph in the PDF'
        out.append(
            {
                'what': PREFIXES[5] + f'{len(moved) + len(apart)} on {first_pages(ps, cite)}',
                'pages': ps,
                'structure_rule': 'drop_caps',
                'why': why,
            }
        )
    for nb in notes_built(found):
        ps, whys = set(), []
        if not nb['headed']:
            ps.add(notes_on(nb)[0])
            whys.append(
                'no "Notes" heading was found where they begin, so check on the page that these are the book\'s notes'
            )
        if nb.get('left'):
            k = len(nb['left'])
            ps |= set(nb['left'])
            whys.append(
                f'{k} {"note was" if k == 1 else "notes were"} left as ordinary text on {first_pages(nb["left"], cite)}, because where '
                f'{"it begins or ends" if k == 1 else "they begin or end"} could not be read clearly. Tag {"it as a note" if k == 1 else "each one as a note"}'
            )
        if nb.get('problems'):
            k = nb['problems']
            ps |= set(nb['problem_pages'])
            whys.append(
                f'the check of the finished PDF could not confirm {k} {"place" if k == 1 else "places"}'
                + (f' on {first_pages(nb["problem_pages"], cite)}' if nb['problem_pages'] else '')
                + '. Compare the notes there with the page'
            )
        if nb.get('maybe'):
            ps |= set(nb['maybe'])
            whys.append(
                f'after the last note of a chapter, text on {first_pages(nb["maybe"], cite)} may be another note whose number was misread, and it was left as '
                'ordinary text. If it is one, tag it as a note'
            )
        if nb.get('goes_on'):
            ps |= set(nb['goes_on'])
            whys.append(
                f"the count of notes goes on after the end of a chapter's notes on {first_pages(nb['goes_on'], cite)}, and those notes were not tagged. "
                'Tag each one as a note'
            )
        if nb.get('last_note'):
            ps |= set(nb['last_note'])
            whys.append(
                f'the last note of a chapter took in text on {first_pages(nb["last_note"], cite)} that had a tag of its own. Check on the page that it belongs to the note'
            )
        if nb.get('tagged_early'):
            ps |= set(nb['tagged_early'])
            whys.append(
                f'text on {first_pages(nb["tagged_early"], cite)} comes before the first note in the tag order, although it is printed after it, '
                f'and any notes on {"that page" if len(nb["tagged_early"]) == 1 else "those pages"} were not tagged'
            )
        if nb.get('not_followed'):
            ps.add(nb['pages'][1])
            whys.append(
                f'the pages after {cite(nb["pages"][1])} could not be checked for more notes. If the notes go on there, tag each one as a note'
            )
        aft = nb.get('after')
        if aft and not set(range(aft['pages'][0], aft['pages'][1] + 1)) <= set(
            found.get('notes') or []
        ):  # else "Structure to check" counts them
            ps |= set(range(aft['pages'][0], aft['pages'][1] + 1))
            k = aft['notes']
            whys.append(
                f'{"at least " if aft.get("more") else ""}{k} more numbered {"note follows" if k == 1 else "notes follow"} on {cite_range(*aft["pages"])}, '
                f'after {"the last note tagged" if nb.get("named") else "the pages the AI named"}, and {"is" if k == 1 else "are"} not tagged as {"a note" if k == 1 else "notes"}'
            )
        if whys:
            out.append(
                {
                    'what': PREFIXES[6] + f'{nb["notes"]} on {spans(notes_on(nb), cite, cite_range)}',
                    'pages': sorted(ps),
                    'structure_rule': 'notes_built',
                    'why': '; '.join(whys),
                }
            )
    stars = set(found.get('starred') or []) - set(apart_from)
    stars = sorted(
        (stars if len(stars) >= STAR_PAGES else set()) | set(found.get('footnotes') or []) - set(apart_from)
    )  # a sure one is listed on any number of pages
    if stars:
        out.append(
            {
                'what': PREFIXES[7]
                + f'{len(stars)} page{"" if len(stars) == 1 else "s"} are not tagged as notes: {first_pages(stars, cite)}',
                'pages': stars,
                'structure_rule': 'starred',
                'why': 'a screen reader reads each one as ordinary text, wherever it stands on the page. Tag each as a note, after the words it belongs to',
            }
        )
    parts = []
    if contents:
        parts.append(f'contents page not tagged as contents ({first_pages(contents, cite)})')
    if items:
        parts.append(
            f'contents entries that appear to hold several entries ({len(items)} on {first_pages(items, cite)})'
        )
    if found.get('notes'):
        parts.append(f'notes tagged as lists, not as notes ({spans(found["notes"], cite, cite_range)})')
    for kind, words in (
        ('index', 'index pages not tagged as an index'),
        ('bibliography', 'bibliography pages with no entry tags'),
    ):
        ps = [x['page'] for x in found.get('backmatter') or [] if x['kind'] == kind]
        if ps:
            parts.append(f'{words} ({spans(ps, cite, cite_range)})')
    bare = {x['page'] for x in found.get('backmatter') or [] if x['kind'] == 'bibliography'}
    loose = [x for x in untagged or [] if x.get('page') and x['page'] not in bare]
    if loose:
        k = len(loose)
        first = loose[0]
        parts.append(
            f'bibliography entries without a tag ({k} on {first_pages(sorted({x["page"] for x in loose}), cite)}, {"" if k == 1 else "the first "}starting "{first["starts"]}"'
            + (f', in {first["pieces"]} pieces' if first.get('pieces') else '')
            + ')'
        )
    if found.get('labels'):
        ps = [x['page'] for x in found['labels']]
        parts.append(f'chapter labels read apart from their titles ({len(ps)}: {first_pages(ps, cite)})')
    if parts:
        ps = sorted(
            set(contents)
            | set(items)
            | set(found.get('notes') or [])
            | {x['page'] for x in found.get('backmatter') or []}
            | {x['page'] for x in found.get('labels') or []}
            | {x['page'] for x in loose}
        )
        out.append(
            {
                'what': PREFIXES[2] + '; '.join(parts),
                'pages': ps,
                'structure_rule': 'structure',
                'why': 'the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF',
            }
        )
    return out, dict(by_rule)


def _ranges(ps):
    """Pages as [first, last] ranges."""
    out = []
    for p in sorted(set(ps)):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def spans(ps, cite, cite_range):
    """Pages as ranges: "PDF 294–307 (printed 267–280), PDF 312"."""
    out = _ranges(ps)
    shown = ', '.join(cite_range(x, y) for x, y in out[:SHOWN])
    more = len(out) - SHOWN
    return shown + (f' and {more} more' if more > 0 else '')
