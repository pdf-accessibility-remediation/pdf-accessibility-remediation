"""lib/equations.py: numbered equations on a page, for verify.py (#227, 181c). A report only: math goes to a person, so the pages are
listed and nothing is described, transcribed or changed. lib/textpages.py's formula_lines() is another rule for another question: it
looks for "k = 3" anywhere on a scan's page and knows no equation number, so ordinary tables and sentences would be listed here.

    numbered(lines)   the equations on one page that carry a number at the right, from verify.py's printed lines
    math_font(name)   whether a font's name is that of a math font: a page that prints with one usually holds formulas

It finds only equations numbered at the right. One with no number or with its number at the left, one whose relation sign or number
the text layer lost, and one whose number stands on another line are missed, so no result is no proof that a book has no equations."""

import re

NUMBER = re.compile(r'\((?:[A-Z]\.?)?\d{1,3}(?:[.\-–]\d{1,3})?[a-z]?\)[.,;]?')  # (3), (2.4), (14a), (A7)
RELATION = re.compile('[=≥≤≠≈≡<>∈⊂⊆∼≅]')
COUNT = re.compile(
    r'[(\[]{0}(?:[;,]{0})*[)\]]'.format('[A-Za-z]{1,3}[=<>≤≥][\\d.,]+')
)  # "(N=120)", "[n=12;p<.05]": a table's own figures, whose signs make no equation
GROUP = re.compile(
    r'[<>≤≥]\d[\d.,]*(?:[^\W\d_]{3,})?'
)  # "≥65years", "<20": a table row's own name, when a figure of the row follows it
FIGURE = re.compile(r'[\d.,%]*\d[\d.,%]*')
# the fonts that programs set math with, by name (#227): TeX's own (CMMI10, cmsy7, MSBM10, EUFM10, rsfs10, txsy, pxmi), MathTime's (MTMI), MathType's
# (MT Extra, Euclid Symbol) and any with the word Math of its own (CambriaMath-Regular, MathematicalPi-One). Plain Symbol is no sign of math: books print
# bullets and Greek letters with it. Neither is Eurostile, Euclid as a text face, or a TeX text font (CMR10, TeXGyreTermes)
MATH_FONT = re.compile(
    r'(?i:cm(?:mi|sy|ex|bsy|mib)|ms[ab]m|eu(?:f[mb]|r[mb]|s[mb]|ex)(?=\d)|mt(?:mi|syb?|ex(?:tra)?)|rmtmi|rsfs|(?:new)?[tp]x(?:b?mi|b?sy|b?ex)[a-c]?'
    r'|lucidanewmath|euclid(?:symbol|extra|fraktur|mathone|mathtwo))\d*(?![a-z])'
)
MATH_WORD = re.compile(r'Math(?:ematical?)?(?![a-z])|MATH(?![A-Z])')
APART = 1.5  # times the type size: a gap that parts a line, and that stands before the number
RIGHT, COLUMN = 25, 12  # pt: how near the number ends to the page's usual right edge, or to its column's
LONG = 15  # characters: a piece of a line this long shows where its column ends


def math_font(name):
    """Whether a font's name ("ABCDEF+CMMI10") is that of a math font."""
    name = re.sub(r'[-_ ]', '', str(name or '').split('+')[-1])
    return bool(MATH_FONT.match(name) or MATH_WORD.search(name))


def _pieces(chars):
    """A printed line's characters, left to right, parted where a gap is wider than APART times the type size."""
    out = []
    for c in sorted(chars, key=lambda c: c['x0']):
        if out and c['x0'] - out[-1][-1]['x1'] < APART * max(1, c['size']):
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _relates(pieces):
    """Whether the first of these pieces, the ones from it to the equation's number, holds a relation sign of its own."""
    first, *rest = [''.join(c['text'] for c in p) for p in pieces]
    first = COUNT.sub('', first)
    m = GROUP.match(first)
    if m and (
        first == m.group()
        and rest
        and FIGURE.fullmatch(rest[0])
        or m.group()[-1].isalpha()
        and FIGURE.fullmatch(first[m.end() :])
    ):
        return False
    return bool(RELATION.search(first))


def numbered(lines):
    """[{'number', 'runs'}] for the page's numbered equations. lines: [top, bottom, chars] as verify.py groups them. An equation's
    number is a piece of a line on its own, with something before it, and either
        it ends the line at the page's right edge (the 80th of 100 line ends), with a relation sign anywhere before it, or
        it ends where a column ends (another piece of LONG characters ends there), with a relation sign in the piece just before it.
    A sign inside a count in brackets (COUNT) is no relation sign, and neither is one that opens a row's name before a figure (GROUP),
    so the table rows "Total (N = 120) 45.0 (46)" and "≥ 65 years 120 (12.3)" are no equations. "y ≥ 0 (3)" stays one, and so does the
    row "r = .45 45.0 (46)", which reads like one.
    runs: the (stream, MCID) runs of the nearest piece before it that holds a relation sign, to tell which tag holds the equation."""
    page = [[c for c in L[2] if c['text'].strip() and c.get('upright', True)] for L in lines]
    page = [cs for cs in page if cs]
    texts = [''.join(c['text'] for c in cs) for cs in page]
    if not any(')' in t and RELATION.search(t) for t in texts):
        return []  # nearly every page ends here
    parted = [_pieces(cs) for cs in page]
    ends = sorted(max(c['x1'] for c in cs) for cs in page)
    right = ends[int(len(ends) * 0.8)]
    columns = [s[-1]['x1'] for L in parted for s in L if len(s) >= LONG]
    out = []
    for L, t in zip(parted, texts):
        if ')' not in t or not RELATION.search(t):
            continue
        for k in range(1, len(L)):
            number = ''.join(c['text'] for c in L[k]).replace(' ', '')
            x1 = L[k][-1]['x1']
            if not NUMBER.fullmatch(number):
                continue
            at = next((j for j in range(k - 1, -1, -1) if _relates(L[j:k])), None)
            if at is None:
                continue
            if (k == len(L) - 1 and x1 >= right - RIGHT) or (
                at == k - 1 and any(abs(e - x1) <= COLUMN for e in columns)
            ):
                out.append({'number': number, 'runs': sorted({(c.get('mcs'), c.get('mcid')) for c in L[at]}, key=str)})
    return out
