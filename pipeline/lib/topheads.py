"""lib/topheads.py: which short lines at the top or bottom of a page are running heads or page numbers, and which may be headings (#227).

A heading can be the first line of a page, where running heads stand. So a line there is judged by what its whole printed line shows, not by
its place alone. It only judges: the audit lists a possible heading for the AI, and counts the lines it leaves out with their reason.

    judge(lines, headings)   {id(line): 'running_head' | 'page_number' | 'unclear'}; a line that isn't in it shows no sign of either
    of_tag(tops, lines, told)   the same for a tag that holds one or more of the lines, or 'joined': a running head and other text in one tag

lines: edgelines.page_lines() of every page, with those of the text the file already hides. headings: [(page, text)] of the headings and
the lines that look like one. Two things tell a running head: its page's own number, or the same words at the same edge of the pages around
it. A line is unclear when only one sign speaks for a running head and nothing settles it. Only the outermost line of an edge is judged
by its words: a family's name under the name of each plant comes back page after page too, and is no running head.
"""
import collections, re, statistics
from lib import bandlines, pagenums, runheads

NEAR, MIN = runheads.NEAR, 2     # pages each way; other pages there that must agree
NEXT = 2                         # a running head stands on the next page or the one after it too; "Exercises" that opens a page now and then doesn't
PLACE = 8                        # pt: how far apart one running head stands on two pages of a skewed scan
LETTERS = 3                      # letters a line needs before its words can be compared (two of Chinese, Japanese or Korean)
SURE, SURE_LABEL = 10, 100       # a lower number can also be a chapter's or an entry's own ("1 Introduction" on page 1, "Appendix 12")
ENTRY = re.compile(r'\s*\d+[.)]\s+[^\W\d]')    # "23. Abutilon": how an entry's number is printed, seldom a page's
MARKS = {'unclear': '', 'joined': ', after a running head'}      # what the digest says beside the edge a line stands at
FORMAT = ('. edge: the line stands at that edge of its page and may be a running head or a page number: decide it from its words, its page and its neighbors. '
          '"after a running head": the tag holds the running head and other text. When that text is a heading, retype the tag and hide the running head with a text rule')


def _letters(t): return sum(1 + (c > '⺀') for c in t if c.isalpha())


def _own(rows):
    """{page: how far the page numbers around it stand from the pages' places in the file}: what tells a page number from an exhibit's. They
    are read from the outermost lines, and a second count that runs along beside them ("Exhibit 15", "Exhibit 16") isn't one. Nor is a count that
    only stands beside words that never come back ("23. Abutilon", one plant to a page) where numbers alone on their lines give the pages another one."""
    at, alone, worded = (collections.defaultdict(set) for _ in range(3)); heads = collections.defaultdict(lambda: collections.defaultdict(set))
    for xs in rows.values():
        for x in xs:
            for n in x['numbers']:
                if n['end']: at[tuple(n['off'])].add(x['page'])
                if n['end'] and pagenums.number(x['text']): alone[tuple(n['off'])].add(x['page'])
                elif n['end'] and _letters(x['text']) >= LETTERS:
                    off = tuple(n['off']); ws, number = _read(x, {off}); worded[off].add(x['page'])
                    if number is not None and (len(ws) > 1 or x['text'].split()[-1] == ws[0]):      # else a label with its own number, such as "Exhibit 15"
                        heads[off][''.join(c for c in ' '.join(ws).casefold() if c.isalpha())].add(x['page'])
            if _letters(x['text']) >= LETTERS and not pagenums.number(x['text']): break
    def near(ps, p): return sum(0 < abs(q - p) <= NEAR for q in ps)
    seen = collections.defaultdict(dict)
    for off, ps in at.items():
        for p in {q for p in ps for q in range(p - NEAR, p + NEAR + 1)}:
            n = near(ps, p)
            if n >= MIN: seen[p][off] = n
    out = {}
    for p, offs in seen.items():
        proven = {o for o in offs if near(alone[o], p) >= MIN}
        words = {o for o in offs if near(worded[o], p) >= MIN and not any(near(ps, p) >= MIN for ps in heads[o].values())}
        out[p] = {o for o, n in offs.items() if 2 * n >= max(m for (kind, _), m in offs.items() if kind == o[0]) and (o in proven or o not in words or not any(o[0] == k for k, _ in proven))}
    return out


def _read(x, own):
    """(the line's words without the page's own number, that number or None; 0 when OCR misread its figures, see bandlines.without_page)."""
    ws = x['text'].split()
    for kind, off in sorted(own):
        v = x['page'] + off
        if kind == 'arabic':
            rest, had = bandlines.without_page(x, off)
            if had: return rest, v if sum(c.isdigit() for c in x['text']) > sum(c.isdigit() for w in rest for c in w) else 0
            if v >= SURE_LABEL and len(ws) > 1 and runheads.value(ws[-1]) == (kind, v): return ws[:-1], v
        elif len(ws) > 1:
            if runheads.value(ws[0]) == (kind, v): return ws[1:], v
            if runheads.value(ws[-1]) == (kind, v) and not bandlines.NAMED.fullmatch(re.sub(r'\W', '', ws[-2])): return ws[:-1], v
    return ws, None


def _lone(x, own):
    """A number alone on its line that fits the pages around it, also when OCR misread its figures ("Ill" for 111)."""
    alone = {**x, 'text': '- ' + ''.join(x['text'].split())}
    return pagenums.number(x['text']) and any(tuple(n['off']) in own for n in x['numbers']) or any(kind == 'arabic' and bandlines.without_page(alone, off)[1] for kind, off in own)


def _look(x, own):
    ws, number = _read(x, own); label = len(ws) > 1 and bandlines.NAMED.fullmatch(re.sub(r'\W', '', ws[-2]))
    return {**x, 'line': x, 'own': number, 'words': ''.join(c for c in ' '.join(ws).casefold() if c.isalpha()), 'inside': [v for w in ws if (v := runheads.value(w))],
            'odd': number is None and not label and any(n['end'] for n in x['numbers'])}      # a number at its end that no page around it confirms


def _same(a, b):
    """The same words, and the same numbers inside them ("Lesson 3" isn't "Lesson 4"). A number at its end may be the page's, misread."""
    return bandlines.same_letters(a['words'], b['words']) and (a['inside'] == b['inside'] or a['odd'] and bool(b['own']))


def judge(lines, headings=()):
    told, rows, first, under = {}, collections.defaultdict(list), [], []
    for x in sorted(lines, key=lambda x: x['at']): rows[(x['page'], x['where'])].append(x)
    own = _own(rows)
    for (page, _where), xs in rows.items():
        mine, out = own.get(page, set()), False
        for x in xs:
            if _lone(x, mine): told[id(x)] = 'page_number'
            elif _letters(x['text']) >= LETTERS and not pagenums.number(x['text']): (under if out else first).append(_look(x, mine)); out = True
            elif pagenums.number(x['text']) and not out: told[id(x)] = 'unclear'                  # it may be a chapter's
    at = collections.defaultdict(list); sure, rest = [], []
    for a in first: at[(a['page'], a['where'])].append(a)
    for a in first:
        mates = [b for q in range(a['page'] - NEAR, a['page'] + NEAR + 1) if q != a['page'] for b in at.get((q, a['where']), ()) if abs(b['at'] - a['at']) <= PLACE and _same(a, b)]
        size = statistics.median(b['size'] for b in mates) if mates else a['size']; first_page = all(b['page'] > a['page'] for b in mates)
        capitals = collections.Counter(b['capitals'] for b in mates if b['capitals']).most_common(1)
        if a['own'] is not None: head = (a['own'] >= SURE and not ENTRY.match(a['text']) or bool(mates)) and not (first_page and a['size'] > bandlines.TITLE_HEAD * size)
        else: head = (len({b['page'] for b in mates}) >= MIN and min(abs(b['page'] - a['page']) for b in mates) <= NEXT and not first_page
                      and a['size'] <= bandlines.LARGER * size and not (capitals and a['capitals'] and capitals[0][0] != a['capitals']))
        if head: told[id(a['line'])] = 'running_head'; sure.append(a)
        elif mates or a['own'] is not None or a['odd']: told[id(a['line'])] = 'unclear'
        else: rest.append(a)
    for a in under:                                              # a second line of the head: only its page's number tells
        if a['own'] is not None and a['own'] >= SURE: told[id(a['line'])] = 'unclear' if ENTRY.match(a['text']) else 'running_head'
    said = collections.defaultdict(set)
    for p, t in headings: said[''.join(c for c in t.casefold() if c.isalpha())].add(p or 0)
    for a in rest:                                               # its words come back nowhere: does it stand where the heads around it do, or say a heading again?
        heads = [b for b in sure if b['where'] == a['where'] and abs(b['page'] - a['page']) <= NEAR]
        placed = len(heads) > MIN and abs(statistics.median(b['at'] for b in heads) - a['at']) <= bandlines.HEIGHT and a['size'] <= bandlines.LARGER * statistics.median(b['size'] for b in heads)
        if placed or any(0 < a['page'] - p <= NEAR for p in said.get(a['words'], ())): told[id(a['line'])] = 'unclear'
    return told


def line_at(top, lines):
    """The printed line a character stands on, by where it starts. lines: one page's, each with 'top' and 'bottom'."""
    return next((x for x in lines if x['top'] - .1 <= top < x['bottom']), None)


def of_tag(tops, lines, told):
    """tops: where the tag's characters start."""
    found = {id(x): told.get(id(x)) for t in tops if (x := line_at(t, lines)) is not None}.values()
    out = [f for f in found if f in ('running_head', 'page_number')]
    if out and len(out) == len(found): return 'running_head' if 'running_head' in out else 'page_number'
    return 'joined' if out else 'unclear' if 'unclear' in found else None
