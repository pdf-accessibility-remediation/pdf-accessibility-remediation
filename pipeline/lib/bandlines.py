"""lib/bandlines.py: whole printed lines at the top and bottom of the page, and what tells a running head from the section title that has the
same words (#227, 169d and 171r). It only reads and compares: no tag, page or text is changed and nothing is hidden because of it.

    line(chars, text, page, at)   one printed line: its letters, its numbers, its type size, its capitals and its distance at from the page edge
    usual(lines)                  what the running heads of one rule or one group have in common
    alike(a, b, own)              the same head, allowing for OCR slips in its letters
    signs(x, u, pages)            what makes line x look like a title among such heads: [] for an ordinary running head
    outsized(sizes, body)         which of one rule's lines are set as a title is: far larger than the rule's others and than the text
    in_a_row(lines)               which of those are running heads after all: the same words and numbers, as large, page after page

A section often opens with a title that has the running head's own words, in the same place on the page. No one sign tells them apart, so
four are read: the title lacks the page number the heads carry ('no number'), is larger ('larger type'), or is printed in other capitals
('other capitals'); and where the heads carry no page number at all, the first page of each run of pages may be the title ('first page').
"""
import collections, difflib, re, statistics
from lib import runheads

SLIP, SLIP_MIN = .10, 10    # an OCR slip: at most this share of the letters differs, and never in a head with fewer letters
HEIGHT = 4                  # pt: how far a running head stands from the usual height of its like
LARGER = 1.18               # times the usual type size: larger type (runheads.mark's measure)
TITLE_HEAD, TITLE_BODY = 1.3, 1.2      # times the rule's other lines, and times the text: a line this large is the section's title (187c: a head
TITLE_LETTERS = 3                      # reaches 1.23, the smallest title is 1.4); a line with fewer letters, a number, has no size to judge
ROW, ROW_NEAR = 3, 4        # as large on this many pages, each at most so many pages after the last (a head on left pages only skips an opening)
CASED = 4                   # letters with a capital form a line needs before its capitals say anything
TITLE = ('no number', 'larger type', 'other capitals', 'first page')


def line(chars, text, page, at):
    words = [t for t in text.split() if re.search(r'\w', t)]; numbers = []
    for i, t in enumerate(words):
        v = runheads.value(t)
        if v: numbers.append({'end': i in (0, len(words) - 1), 'kind': v[0], 'value': v[1], 'off': (v[0], v[1] - page)})
    cased = [c for c in text if c.upper() != c.lower()]; up = sum(c == c.upper() for c in cased) / len(cased) if len(cased) >= CASED else None
    sizes = letter_sizes(chars)
    return {'page': page, 'text': text, 'at': at, 'letters': ''.join(c for c in text.casefold() if c.isalpha()), 'numbers': numbers,
            'size': statistics.median(sizes) if sizes else 0, 'capitals': None if up is None else 'all' if up >= .9 else 'some' if up <= .5 else None}


def letter_sizes(chars): return [c.get('size') or 0 for c in chars if c['text'].isalpha()]


def outsized(sizes, body):
    """sizes: {line: the type size of its letters}, every line one rule would hide. body(line): the size of the text left on its page. The
    lines the rule also takes but that are printed as a title is; a rule's only line has nothing to be compared with."""
    out = set()
    for k, s in sizes.items():
        rest = [x for j, x in sizes.items() if j != k]
        if rest and s > TITLE_HEAD * statistics.median(rest) and (b := body(k)) and s > TITLE_BODY * b: out.add(k)
    return out


def in_a_row(lines):
    """lines: {line: (its page, its type size, its text)}, the outsized ones of one rule. Those that are running heads after all: one
    part of the book sets its heads larger and shows them page after page, while a title opens its section and stands alone (192r F1).
    "Lesson 1" and "Lesson 2" are two titles, and so are "Appendix A" and "Appendix B" (194r R1): the letters must be the same, with no
    slip allowed, since a hidden title is worse than a head that is still read."""
    rows, says = [], {k: words_and_numbers(text) for k, (_page, _size, text) in lines.items()}
    def one_head(j, k):
        (a, m), (b, n) = says[j], says[k]; moved = [(v, w) for v, w in zip(m, n) if v != w]
        return a == b != '' and len(m) == len(n) and len(moved) < 2 and all(v[0] == w[0] and w[1] - v[1] == lines[k][0] - lines[j][0] for v, w in moved)
    for k, (page, size, _text) in sorted(lines.items(), key=lambda x: x[1][0]):
        for row in rows:
            p, s, _t = lines[row[-1]]
            if page - p <= ROW_NEAR and max(s, size) <= LARGER * min(s, size) and one_head(row[0], k) and one_head(row[-1], k): row.append(k); break
        else: rows.append([k])
    return {k for row in rows if len({lines[k][0] for k in row}) >= ROW for k in row}


def words_and_numbers(text):
    """A line's letters, and its numbers in order, roman ones too. A number is found without a space before it as well ("Lesson1")."""
    letters, numbers = '', []
    for t in text.split():
        for part in [t] if runheads.value(t) else re.findall(r'\d+|[^\W\d_]+', t):
            v = runheads.value(part)
            if v: numbers.append(v)
            else: letters += part.casefold()
    return letters, numbers


def usual(lines):
    """own: how far the page numbers on these lines stand from the pages' places in the file, which tells a page number from a chapter's.
    fixed: the numbers that are part of the head ("World War 2"), the same on page after page."""
    offs = collections.Counter(n['off'] for x in lines for n in x['numbers'] if n['end'])
    same = collections.Counter(v for x in lines for v in {(n['kind'], n['value']) for n in x['numbers']})
    caps = collections.Counter(x['capitals'] for x in lines if x['capitals']).most_common(1)
    u = {'own': {o for o, k in offs.items() if k > 1} or set(offs), 'fixed': {v for v, k in same.items() if k > 1}, 'at': statistics.median(x['at'] for x in lines),
         'size': statistics.median(x['size'] for x in lines), 'capitals': caps[0][0] if caps else None}
    return {**u, 'numbered': 2 * sum(has_number(x, u) for x in lines) >= len(lines)}


def has_number(x, u):
    """A page number stands at either end of the line: one that fits the pages around it, or any in figures that isn't part of the head
    itself (OCR misreads some)."""
    return any(n['end'] and (n['off'] in u['own'] or n['kind'] == 'arabic' and ('arabic', n['value']) not in u['fixed']) for n in x['numbers'])


def alike(a, b, own=frozenset()):
    """The same printed words. The letters may differ by a slip in a head long enough to tell; a number that isn't the page's own never."""
    rest = [sorted((n['kind'], n['value']) for n in x['numbers'] if not (n['end'] and n['off'] in own)) for x in (a, b)]
    if rest[0] != rest[1]: return False
    return same_letters(*(without_own(x, own) for x in (a, b)))


def same_letters(p, q):
    if p == q: return bool(p)
    if min(len(p), len(q)) < SLIP_MIN: return False
    ops = difflib.SequenceMatcher(None, p, q, autojunk=False).get_opcodes()
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in ops if op != 'equal') <= SLIP * max(len(p), len(q))


def without_own(x, own):
    """The line's letters without a page number printed in letters ("xiv")."""
    words = [t for t in x['text'].split() if re.search(r'\w', t)]; roman = {n['value'] for n in x['numbers'] if n['end'] and n['off'] in own and n['kind'] == 'roman'}
    if not roman: return x['letters']
    mine = {('roman', v) for v in roman}
    keep = [t for i, t in enumerate(words) if not (i in (0, len(words) - 1) and runheads.value(t) in mine)]
    return ''.join(c for c in ' '.join(keep).casefold() if c.isalpha())


def signs(x, u, pages):
    """pages: every page that shows the head, x's own included."""
    first = not u['numbered'] and not any(x['page'] - runheads.NEAR <= p < x['page'] for p in pages)
    return [w for w, seen in zip(TITLE, (u['numbered'] and not has_number(x, u), u['size'] and x['size'] > LARGER * u['size'],
                                         x['capitals'] and u['capitals'] and x['capitals'] != u['capitals'], first)) if seen]


def clear(found):
    """Two signs, one of them the missing page number: the title. One sign alone may be an OCR slip, so it stays unclear."""
    return 'no number' in found and len(found) > 1
