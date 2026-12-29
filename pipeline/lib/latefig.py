"""latefig.py: where a figure or table that is read far from its page goes back into the text (#227). No PDF library: it works on
plain blocks, so apply.py keeps its own tree walk and the tests need no PDF.

    from lib import latefig
    latefig.kind(type, text, kids)        # 'fig' | 'cap' | 'text': what one tag is, from the kinds of the tags in it
    latefig.host(blocks, page, unit)      # the one long section whose text covers the page, or (None, why)
    latefig.landing(blocks, host, page, text, unit, inset)   # the host's text block the figure is read after, or (None, why)
    latefig.left_edge(lines, others)      # the page's normal left edge; latefig.inset(a, z, usual) uses it
    latefig.asked(rows, pages, before)    # a move the AI asks for is one of the sections readorder.read_late lists, near its page
    latefig.stays(wo)                     # the moves a person left out: work order key figures_stay
    latefig.review(wo)                    # what the review page showed of the moves: work order key figure_review
    latefig.pairs(kinds)                  # which caption belongs to which figure, for figures and captions read one after another

A block is {id, path, at, pages, kind, heading, list}: one tag in a section, in reading order. path is the ids of the sections and
Divs it stands in, the nearest last, at its place in the whole reading order, pages its PDF pages in order. A list's text has one
line for each of its items.

A figure is only moved to a place between two whole paragraphs of its own page. When there is no such place it stays where it is,
and the reviewer's list names it: a row in the list is better than a figure inside a sentence.
"""

import re

SMALL = 2  # a figure section holds at most so many pages (as readorder.read_late)
LONG = 3  # a section of text covers a figure's page only when it runs over so many pages
STEPS = 2  # so many blocks past the last one of the page may be tried for a place between two paragraphs
FIGURES = ('Figure', 'Table')
NUMBER = r'[A-Z]?\d+(?:[.\-–—]\d+)*[A-Z]?(?![^\W\d_])'
LABEL = re.compile(
    rf'\s*((?:fig(?:ure|s)?|maps?|tables?|plates?|charts?|diagrams?|illustrations?|graphs?)\b\.?\s*{NUMBER})((?:\s*(?:,|and|&|to|[-–—])\s*{NUMBER})*)',
    re.I,
)
GOES_ON = re.compile(
    r'\s+(?!cont(?:inued|[.’\']))[^\W\d_]', re.I
)  # a word after the number, "(continued)" and "cont." aside
NOTE = re.compile(r'\s*(?:notes?|sources?)\s*:', re.I)  # the line printed under a caption
LINE = 40  # a text shorter than this is a line of its own
PANEL = 3  # a panel letter: "a", "(b)"
END = re.compile(r'[.!?…。！？।؟۔][\'"’”)\]»」』\s]*(?:[\d,*†‡]+[\'"’”)\]\s]*)?$')
ABBREVIATIONS = (
    'Dr Mr Mrs Ms Prof St Rev Fr Gen Col Capt Lt Sgt Hon Gov Sen Rep Mt vs cf e.g i.e viz ca vol vols p pp fig figs ch chap ed eds trans'
).split()
ABBREVIATED = re.compile(
    r'(?:^|[\s(\[“‘"\'–—-])(?:'
    + '|'.join(
        a[0] + ''.join(re.escape(c) for c in a[1:]) if a[0].isupper() else f'[{a[0].upper()}{a[0]}]' + re.escape(a[1:])
        for a in ABBREVIATIONS
    )
    + r'|(?<=\s)Nos?)\.$'
)
INITIAL = re.compile(r'(?:^|[^\w.])((?:[A-Z]\.)*[A-Z])\.$')  # "J.", "J. R.", "J.R."
SHORT_NAMES = {
    'I',
    'V',
    'X',
    'U.S',
    'U.K',
    'U.N',
    'U.S.A',
    'U.S.S.R',
    'D.C',
    'B.C',
    'A.D',
    'B.C.E',
    'C.E',
    'A.M',
    'P.M',
    'B.A',
    'M.A',
    'M.D',
}  # "World War I.", "in the U.S."
ITEM = re.compile(
    r'\s*(?:[^\w\s"\'“‘(\[«「]\s*\S|[(\[]?(?:\d{1,3}|[A-Za-z]|[ivxlc]+)[.)\]]\s)'
)  # a bullet, "3.", "b)", "(iv) "


def kind(mapped, text, kids=()):
    """What a tag is. mapped: its standard type; text(): its own words, read only when needed; kids: the kinds of the tags in it.
    fig: a figure or table, with nothing beside it but its caption and its panel letters. cap: a caption alone. text: anything
    else, so also a figure's section that holds other text."""
    if mapped in FIGURES:
        return 'fig'
    if mapped == 'Caption':
        return 'cap'
    ks = set(kids)
    if ks and ks <= {'fig', 'cap'}:
        return 'fig' if 'fig' in ks else 'cap'
    if ks:
        return 'text'
    t = text().strip()
    return 'cap' if named(t) or len(t) <= PANEL else 'text'


def label(t):
    """The name a caption begins with ("Figure 8.1", "Tables 3 and 4"), or None. "Table 3 shows …" is a sentence of the text: a small
    letter follows the number."""
    m = LABEL.match(t)
    if not m:
        return None
    w = GOES_ON.match(t[m.end() :])
    return None if w and w[0][-1].islower() else ' '.join((m[1] + m[2]).split())


def named(t):
    """The text says it belongs to a figure or table: "Figure 3 …", "Note: …", "Source: …"."""
    return bool(label(t) or NOTE.match(t))


def note(t):
    return bool(NOTE.match(t))


def ends(t):
    """The text ends as a sentence does: a full stop, a closing quote or bracket after it, a note's number. "Dr.", "vol." and a name's
    initial are no end."""
    t = t.strip()
    if not END.search(t):
        return False
    i = INITIAL.search(t)
    return not (ABBREVIATED.search(t) or i and i[1] not in SHORT_NAMES)


def runs_on(t):
    """The text begins in the middle of a sentence: its first letter is a small one."""
    m = re.search(r'[^\W\d_]', t or '')
    return bool(m) and m[0].islower()


def _last(t):
    return t.rstrip().rsplit('\n', 1)[-1].strip()


def cut_short(t):
    """A line of a paragraph's length that stops before its sentence does. A short line (a title page's, a heading) is whole."""
    t = _last(t)
    return len(t) >= LINE and not ends(t)


def host(blocks, page, unit=()):
    """(the text blocks of the one section a figure on this page belongs in, None) or (None, why). unit: the ids of the blocks that
    move. The section runs over LONG pages or more, begins on or before the page and reaches it."""
    secs = {}
    for b in blocks:
        if b['kind'] == 'text' and b['pages'] and b['path'] and b['id'] not in unit:
            secs.setdefault(b['path'][-1], []).append(b)
    got = [
        d
        for d in secs.values()
        if max(b['pages'][-1] for b in d) - min(b['pages'][0] for b in d) + 1 >= LONG
        and any(b['pages'][0] <= page for b in d)
        and any(b['pages'][-1] >= page for b in d)
    ]
    if len(got) == 1:
        return got[0], None
    return None, 'no section of text covers its page' if not got else f'{len(got)} sections of text cover its page'


def _after_list(a, z, text):
    """After a list: its last item is whole, and a list that follows begins with a new item (a mark, or a last item that ends)."""
    t = _last(text(a))
    whole = ends(t) or t[-1:].isdigit()
    if z is None or z['heading']:
        return True
    if z.get('list'):
        return bool(ITEM.match(text(z))) or whole and not runs_on(text(z))
    return (whole or len(t) < LINE) and not runs_on(text(z))


def _between(a, z, page, text, plain=False):
    """A figure may be read between block a and block z (None: the section ends): both are whole. plain: a's page has no running text."""
    if a.get('list') and not a['heading']:
        return _after_list(a, z, text)
    if z is not None and runs_on(text(z)):
        return False
    if a['heading']:
        return z is None or z['heading']  # under a heading its text must follow, unless it has none of its own
    if ends(text(a)):
        return True
    t = text(a).strip()  # the last line of a title page: short, and the next page has another style
    return (
        bool(t)
        and (plain or len(t) < LINE)
        and z is not None
        and a['pages'][-1] <= page < z['pages'][0]
        and z.get('style') != a.get('style')
        and t[-1] not in ',:;-‐–—'
    )


UNDER = 0.3  # a style that follows a heading this often is running text: 32 to 85 % in the measured books, quotations and notes 0 to 12 %


def running(d):
    """The styles of the section's running text: the one that stands on the most pages, and the one a paragraph under a heading has."""
    on, n, under = {}, {}, {}
    for a, b in zip([None] + d, d):
        if b['heading']:
            continue
        s = b.get('style')
        on.setdefault(s, set()).update(b['pages'])
        n[s] = n.get(s, 0) + 1
        under[s] = under.get(s, 0) + bool(a and a['heading'])
    return {s for s in on if s == max(on, key=lambda s: len(on[s])) or n[s] >= 3 and under[s] >= UNDER * n[s]}


# The left edge (points): a quotation or a verse set in the book's own paragraph style is known only by where its lines begin.
SAME = 3  # two lines begin at the same place
IN = 6  # a line set in from the page's normal left edge begins at least so far from it
COLUMN = 72  # a second left edge this far to the right may be another column's
DEEPER = 30  # the first line of a paragraph begins at most so far to the right of its other lines


def left_edge(lines, others=()):
    """The normal left edge of a page, or None. lines: (x0, x1, y) of its printed lines. The leftmost place where three lines or more
    begin. others: the edges of the pages before and after it on the same side of the book: where both agree and lie further left,
    a quotation fills this page and they say what is normal. Further left by COLUMN or more, the page has a layout of its own (text beside a picture)."""
    xs = sorted(x[0] for x in lines)
    own = next((x for i, x in enumerate(xs) if i + 2 < len(xs) and xs[i + 2] - x <= SAME), None)
    if (
        len(others) == 2
        and None not in others
        and abs(others[0] - others[1]) < SAME
        and (own is None or IN < own - min(others) < COLUMN)
    ):
        return min(others)
    return own


def columns(lines, edge):
    """The left edges of a page's columns, the first one the normal edge. Another one begins COLUMN points or more to the right, and
    most of the lines that begin there have a line of the column before beside them."""
    out = [edge]
    for x in sorted({x[0] for x in lines}):
        here = [y for a, _, y in lines if x <= a <= x + SAME]
        if (
            x - out[-1] >= COLUMN
            and len(here) > 2
            and 2 * sum(any(a < x - IN and b < x and abs(v - y) <= IN for a, b, v in lines) for y in here) > len(here)
        ):
            out.append(x)
    return out


def set_in(lines, edges, whole=True):
    """(how far a block's lines are set in from the edge of their column, they are one line only, the block has no other line). lines:
    those of the block on a page; whole: it stands on no other page."""
    x = min(a[0] for a in lines)
    return x - max([e for e in edges if e <= x + SAME], default=edges[0]), len(lines) == 1, len(lines) == 1 and whole


def inset(a, z, usual=0):
    """'verse' (two single lines), 'quote' or None: blocks a and z, as set_in() gives them, are both set in and begin at the same place.
    usual: how far the book's paragraphs set in their first line, so that two short paragraphs of the running text don't count."""
    if a is None or z is None:
        return None
    for d, one, _ in (a, z):
        if d <= IN or one and usual and abs(d - usual) <= SAME:
            return None
    (da, one_a, line_a), (dz, one_z, line_z) = a, z
    if abs(da - dz) <= SAME:
        return 'verse' if line_a and line_z else 'quote'
    return 'quote' if one_a != one_z and 0 < (da - dz if one_a else dz - da) <= DEEPER else None


def landing(blocks, d, page, text, unit=(), inset=None):
    """(the block of d the figure is read after, None) or (None, why). d: host's blocks. The last block that begins on or before the
    page is tried first, then the ones after it that begin no later than the next page: the end of a sentence that runs on, a
    quotation after "as follows:". A place where neither side is running text (inside a quotation of several paragraphs, between a verse
    and its translation, between two endnotes) is taken only when there is no better one, on the page's earlier text too. inset(a, z):
    the same said by the page: 'quote' is such a place, and between two lines of a 'verse' no figure is ever read."""
    k = max((j for j, b in enumerate(d) if b['pages'][0] <= page), default=None)
    if k is None:
        return None, 'no text on or before its page'
    if any(b['pages'][0] > page for b in d[:k]):
        return None, 'the text around its page is not in page order'
    sec = d[0]['path'][-1]
    run = [b for b in blocks if b['kind'] == 'text' and b['pages'] and b['id'] not in unit and sec in b['path']]
    after = {a['id']: z for a, z in zip(run, run[1:])}  # what is read next, a box of text inside the section included
    main, second, verse, j, steps = running(d), None, False, k, 0
    plain = not any(b.get('style') in main for b in d if b['pages'][0] <= page <= b['pages'][-1])

    def other(a, z):
        return z is not None and not a['heading'] and not z['heading']

    def aside(a, z):
        return other(a, z) and not main & {a.get('style'), z.get('style')}

    def by_page(a, z):
        return inset(a, z) if inset and other(a, z) and not a.get('list') and not z.get('list') else None

    while j < len(d) and steps <= STEPS and (j == k or d[j]['pages'][0] <= page + 1):
        a, z = d[j], after.get(d[j]['id'])
        quote = aside(a, z)
        title = plain and not a.get('list') and not ends(text(a))
        if _between(a, z, page, text, plain):
            seen = None if quote and title else by_page(a, z)  # the last line of a title page is a place of its own
            if seen == 'verse':
                verse = quote = True
            elif not (quote or seen) or quote and title:
                return a, None
            else:
                second, quote = second or a, True
        j += 1
        steps += not quote  # the paragraphs of one quotation count as one
    for a in reversed(
        d[:k] if second or verse else []
    ):  # the notes begin on the page: before them, after its last paragraph
        if a['pages'][-1] < page:
            break
        z = after.get(a['id'])
        if not aside(a, z) and _between(a, z, page, text) and not by_page(a, z):
            return a, None
    return (second, None) if second else (None, 'no place between two whole paragraphs at its page')


NEAR = 5  # an asked move lands at most so many pages after its section's last page


def asked(rows, pages, before):
    """The move is of a small section read late, whole, back to the pages it stands on. rows: [(first, last)] of the sections
    readorder.read_late lists."""
    return tuple(pages) in rows and pages[1] < before <= pages[1] + NEAR


def stays(wo):
    """The moves a person left out, as the review step wrote them: [{obj, page, by, session}]. Without a name they are nobody's
    decision (an AI's reply can't hold one: workorder_check.py takes the key out)."""
    rows = (wo or {}).get('figures_stay')
    return (
        [r for r in rows if isinstance(r, dict) and isinstance(r.get('obj'), str) and isinstance(r.get('page'), int)]
        if isinstance(rows, list)
        else []
    )


def review(wo):
    """(the moves the review page listed or None, the small sections whose move a person rejected, the moves whose place a person chose), as
    review/core.py figure_review() wrote them: rows of {obj, page}, {pages, by, session} and {pages, before_page}. None without a review, and
    for one whose page could not list them: then every move is made."""
    r = (wo or {}).get('figure_review')
    r = r if isinstance(r, dict) else {}
    pages = lambda k: [
        x
        for x in r.get(k) or []
        if isinstance(x, dict)
        and isinstance(x.get('pages'), list)
        and len(x['pages']) == 2
        and all(isinstance(p, int) for p in x['pages'])
    ]
    s = r.get('shown')
    return (
        [x for x in s if isinstance(x, dict) and isinstance(x.get('page'), int)] if isinstance(s, list) else None,
        pages('refused'),
        pages('placed'),
    )


def pairs(kinds):
    """{place of a caption: place of its figure} for tags read one after another, with no text between them. kinds: 'fig', 'cap' or 'note' (a
    line under a caption, a panel letter). As many captions as figures: the first with the first, and so on. Else a caption belongs to the
    figure before it, or to the one after it when the row begins with a caption. A note belongs to the figure before it."""
    figs, caps = ([i for i, k in enumerate(kinds) if k == w] for w in ('fig', 'cap'))
    if not figs:
        return {}
    if len(figs) == len(caps):
        out = dict(zip(caps, figs))
    else:
        out = {i: _near(figs, i, kinds[0] == 'cap') for i in caps}
    return {**out, **{i: _near(figs, i, False) for i, k in enumerate(kinds) if k == 'note'}}


def _near(figs, i, after):
    before, later = [f for f in figs if f < i], [f for f in figs if f > i]
    return later[0] if later and (after or not before) else before[-1]


MOVED = re.compile(r'\b(?:move[ds]?|moving|put back|placed? back|return(?:ed)? to)\b', re.I)


def unmoved(deferrals, refused, late):
    """{number of an AI deferral (from 0): a sentence} for the ones that speak of a move that was refused: the AI wrote them before
    the check. refused: the page ranges of those moves; late: {page: the last page read before it}, from the finished PDF. The AI's
    words stay as written; a place that is no longer late gets no sentence."""
    out = {}
    for i, d in enumerate(deferrals or []):
        if not isinstance(d, dict) or not MOVED.search(f'{d.get("what")} {d.get("why")}'):
            continue
        said = {p for p in d.get('pages') or [] if isinstance(p, int)}
        pr = d.get('page_range')
        if isinstance(pr, list) and len(pr) == 2 and all(isinstance(p, int) for p in pr):
            said |= set(range(pr[0], pr[1] + 1))
        ps = sorted({p for a, b in refused for p in range(a, b + 1)} & said & set(late))
        one = len(ps) == 1
        if ps:
            out[i] = (
                f'The {"move was" if one else "moves were"} not made: '
                + ('PDF ' + ', '.join(map(str, ps[:-1])) + ' and ' + str(ps[-1]) if not one else f'PDF {ps[0]}')
                + f' {"is" if one else "are"} still read after PDF {max(late[p] for p in ps)}, far from where {"it is" if one else "they are"} printed.'
            )
    return out
