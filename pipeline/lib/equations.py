"""lib/equations.py: numbered equations on a page, for verify.py (#227, 181c). A report only: math goes to a person, so the pages are
listed and nothing is described, transcribed or changed. lib/textpages.py's formula_lines() is another rule for another question: it
looks for "k = 3" anywhere on a scan's page and knows no equation number, so ordinary tables and sentences would be listed here.

    numbered(lines)   the equations on one page that carry a number at the right, from verify.py's printed lines

It finds only equations numbered at the right. One with no number or with its number at the left, one whose relation sign or number
the text layer lost, and one whose number stands on another line are missed, so no result is no proof that a book has no equations."""
import re

NUMBER = re.compile(r'\((?:[A-Z]\.?)?\d{1,3}(?:[.\-–]\d{1,3})?[a-z]?\)[.,;]?')      # (3), (2.4), (14a), (A7)
RELATION = re.compile('[=≥≤≠≈≡<>∈⊂⊆∼≅]')
COUNT = re.compile(r'\([A-Za-z]{1,3}[=<>≤≥][\d.,]+\)')     # "(N=120)", "(p<.05)": a table's own figures, whose sign makes no equation
APART = 1.5                                             # times the type size: a gap that parts a line, and that stands before the number
RIGHT, COLUMN = 25, 12                                  # pt: how near the number ends to the page's usual right edge, or to its column's
LONG = 15                                               # characters: a piece of a line this long shows where its column ends


def _pieces(chars):
    """A printed line's characters, left to right, parted where a gap is wider than APART times the type size."""
    out = []
    for c in sorted(chars, key=lambda c: c['x0']):
        if out and c['x0'] - out[-1][-1]['x1'] < APART * max(1, c['size']): out[-1].append(c)
        else: out.append([c])
    return out


def _relates(piece):
    return RELATION.search(COUNT.sub('', ''.join(c['text'] for c in piece)))


def numbered(lines):
    """[{'number', 'runs'}] for the page's numbered equations. lines: [top, bottom, chars] as verify.py groups them. An equation's
    number is a piece of a line on its own, with something before it, and either
        it ends the line at the page's right edge (the 80th of 100 line ends), with a relation sign anywhere before it, or
        it ends where a column ends (another piece of LONG characters ends there), with a relation sign in the piece just before it.
    A sign inside a count in parentheses (COUNT) is no relation sign, so a table's row "Total (N = 120) 45.0 (46)" is no equation.
    runs: the (stream, MCID) runs of the nearest piece before it that holds a relation sign, to tell which tag holds the equation."""
    page = [[c for c in L[2] if c['text'].strip() and c.get('upright', True)] for L in lines]
    page = [cs for cs in page if cs]
    texts = [''.join(c['text'] for c in cs) for cs in page]
    if not any(')' in t and RELATION.search(t) for t in texts): return []        # nearly every page ends here
    parted = [_pieces(cs) for cs in page]
    ends = sorted(max(c['x1'] for c in cs) for cs in page); right = ends[int(len(ends) * .8)]
    columns = [s[-1]['x1'] for L in parted for s in L if len(s) >= LONG]
    out = []
    for L, t in zip(parted, texts):
        if ')' not in t or not RELATION.search(t): continue
        for k in range(1, len(L)):
            number = ''.join(c['text'] for c in L[k]).replace(' ', ''); x1 = L[k][-1]['x1']
            if not NUMBER.fullmatch(number): continue
            at = next((j for j in range(k - 1, -1, -1) if _relates(L[j])), None)
            if at is None: continue
            if (k == len(L) - 1 and x1 >= right - RIGHT) or (at == k - 1 and any(abs(e - x1) <= COLUMN for e in columns)):
                out.append({'number': number, 'runs': sorted({(c.get('mcs'), c.get('mcid')) for c in L[at]}, key=str)})
    return out
