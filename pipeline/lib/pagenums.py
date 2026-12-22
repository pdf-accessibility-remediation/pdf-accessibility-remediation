"""lib/pagenums.py: lines that hold only a number where page numbers stand and are still read as text (#227, 70c B-report).

A report only: nothing here changes a tag or a page, and nothing is hidden because of it. Not every line it finds is a page
number (a catalogue number, a chapter number or a table value can look the same), so each is listed for a person by group.

    zone_line(chars, page, vt, vh)       one printed line of a page, measured from the visible area, or None (not a number line)
    find(lines, owner_of, chain_of, labels)   the candidates with their group, from every page's number lines
    chapters(lines)    those of the "mismatch" group that are probably chapter numbers (report.py lists them apart, not counted)

A candidate is a line in the top or bottom 100 pt whose text, spaces removed, is only a number (arabic or roman) and whose
every run is tagged. In the page-number band (the band rules' area, lib/bands.py's reach(): the top 70 pt or the bottom
60 pt by the glyph top, or the page's first line in the top 15 % or its last line in the bottom 12 %, 137b) it is a
candidate as it is; just outside the band only when number lines (of any state) stand at the same height, within 1 pt, on
3 or more other pages. Groups, the first that applies:
    structure   inside the contents, the index, a list, a table, a note, a link or similar (the final tag tree)
    numeral     a roman numeral in mixed letter case ("Xl"): what it says can't be told
    outside     just outside the area hiding rules reach, at a height page numbers recur at (both glyph edges are given)
    nolabels    the book has no printed page labels (/PageLabels) to compare it with
    mismatch    it differs from its page's printed label
    probable    it equals its page's printed label: probably a page number
A line whose characters mix digits and letters (an OCR misreading such as "I34") is no bare number and is never a candidate."""
import re, collections
from lib import runheads, bands

ZONE, SAME_HEIGHT, RECUR = 100, 1.0, 3                     # 137b: the band itself is lib/bands.py's, shared with apply.py
CHAPTER_START, CHAPTER_PAGES, CHAPTER_MIN = 3, 3, 4        # chapters(): the first number at most, pages apart for each step, numbers at least
EDGE = 2.0      # pt: a lone number is the first (last) line only this close to it; 147b widened bands.EDGE_TOL for matched rules, not for this
STRUCTURE = {'TOC', 'TOCI', 'L', 'LI', 'Lbl', 'LBody', 'Table', 'TR', 'TD', 'TH', 'THead', 'TBody', 'TFoot', 'Note', 'Link',
             'Reference', 'BibEntry', 'Annot', 'Form', 'Figure', 'Caption', 'Index', 'Quote', 'BlockQuote', 'Code', 'Formula'}
GROUPS = ('probable', 'outside', 'sequence', 'mismatch', 'nolabels', 'numeral', 'structure')
WORDS = {'probable': 'equal to the page\'s printed label, probably page numbers',
         'sequence': 'in the book\'s page sequence near the top or bottom of the page, where the height test doesn\'t reach (124b)',
         'outside': 'just outside the area hiding rules reach, at a height page numbers recur at',
         'mismatch': 'different from the page\'s printed label',
         'nolabels': 'in a book with no printed page labels to compare them with',
         'numeral': 'unclear numerals (roman numerals in mixed letter case)',
         'structure': 'inside the contents, the index or another structure'}


def number(text):
    """The squashed text when it is a bare page number (arabic, or roman in one letter case or mixed), else None."""
    t = re.sub(r'\s+', '', text or '')
    if not t or not re.fullmatch(r'[0-9]+|[ivxlcdmIVXLCDM]+', t): return None
    return t if runheads.value(t) else None


def chapters(lines):
    """The lines (find()'s) that are probably chapter numbers, which open a chapter where page numbers stand: a sequence of one
    kind (arabic or roman) that starts at CHAPTER_START or lower, rises by 1 or 2 from each to the next, and stands at least
    CHAPTER_PAGES pages apart for each step, CHAPTER_MIN of them or more. Page numbers rise on every page, so they never form
    one. The longest such sequence, or []."""
    best = []
    for kind in ('arabic', 'roman'):
        pts = [(x['page'], v, x) for x in sorted(lines, key=lambda x: x['page']) for k, v in _values(x['text']) if k == kind]
        to = []                                              # per number: (length of the longest sequence ending here, the one before it)
        for i, (p, v, _x) in enumerate(pts):
            c = (1, None) if v <= CHAPTER_START else (0, None)
            for j in range(i):
                step = v - pts[j][1]
                if to[j][0] >= max(c[0], 1) and 1 <= step <= 2 and p - pts[j][0] >= CHAPTER_PAGES * step: c = (to[j][0] + 1, j)
            to.append(c)
        n, i = max(((c[0], i) for i, c in enumerate(to)), default=(0, None))
        if n < CHAPTER_MIN or n <= len(best): continue
        best = []
        while i is not None: best.append(pts[i][2]); i = to[i][1]
    return best[::-1]


def _values(t):
    """What a number line can say: its value, and for "I" or "II" also 1 or 11, which OCR reads that way."""
    v = runheads.value(t)
    return ([v] if v else []) + ([('arabic', int('1' * len(t)))] if t and set(t) <= {'I', 'l'} else [])


def zone_line(chars, page, vt, vh, edges=(None, None)):
    """One printed line (its characters, whitespace left out) as a number line, or None. Measured from the visible area's top
    vt; vh is its height. edges: lib/bands.py's edge_tops() of the page (page coordinates), so the line knows whether it is
    the page's first or last line (137b)."""
    cs = sorted((c for c in chars if c['text'].strip()), key=lambda c: c['x0'])
    if not cs: return None
    top0 = min(c['top'] for c in cs)
    top, bot = top0 - vt, max(c['bottom'] for c in cs) - vt
    if not (top < ZONE or top > vh - ZONE): return None
    t = number(''.join(c['text'] for c in cs))
    if t is None: return None
    first, last = (e is not None and abs(top0 - e) < EDGE for e in edges)
    return {'page': page, 'text': t, 'top': round(top, 2), 'bottom': round(bot, 2), 'vh': round(vh, 2), 'first': first, 'last': last,
            'size': round(max(c.get('size') or 0 for c in cs), 1),
            'runs': sorted({(c.get('mcs'), c.get('mcid'), c.get('tag') == 'Artifact') for c in cs}, key=str)}


def zone(x): return 'top' if x['top'] < x['vh'] / 2 else 'bottom'
def edge(x): return x['top'] if zone(x) == 'top' else x['vh'] - x['bottom']        # the near edge of the glyphs from the page edge
def in_band(x):
    """Inside the area band rules reach (lib/bands.py's reach(), measured here from the visible top: vt 0)."""
    return bands.reach(zone(x), x['top'], 0, x['vh'], (x['top'] if x.get('first') else None, x['top'] if x.get('last') else None)) is not None


def edges_words(x):
    """Both glyph edges from the nearer page edge, in points."""
    if zone(x) == 'top': return f'glyph top {x["top"]:.1f} pt and bottom {x["bottom"]:.1f} pt below the page top'
    return f'glyph top {x["vh"] - x["top"]:.1f} pt and bottom {x["vh"] - x["bottom"]:.1f} pt above the page bottom'


def find(lines, owner_of, chain_of, labels):
    """lines: every page's number lines (zone_line). owner_of(page, stream, MCID) -> the tag over a run or None; chain_of(tag)
    -> the standard types (role map resolved) from the tag up to the root; labels: {page: printed label} from /PageLabels, or
    None when the book has none. Returns the candidates, each {page, text, label, zone, band, edges, group}."""
    peers = collections.defaultdict(list)                    # (zone, page) -> near edges of every number line, any state
    for x in lines: peers[zone(x)].append((x['page'], edge(x)))
    out = []
    for x in lines:
        runs = x['runs']
        if not runs or any(a or m is None for _s, m, a in runs): continue        # an artifact or untagged glyph: not read as text
        owners = [owner_of(x['page'], s, m) for s, m, _a in runs]
        if any(o is None for o in owners): continue                                # orphan runs are the leftover step's
        band = in_band(x)
        if not band and sum(1 for p, e in peers[zone(x)] if p != x['page'] and abs(e - edge(x)) <= SAME_HEIGHT) < RECUR:
            continue                                                                # just outside: only at a recurring height
        chain = {t for o in owners for t in chain_of(o)}
        lab = None if labels is None else labels.get(x['page'])
        t = x['text']
        group = ('structure' if chain & STRUCTURE else 'numeral' if not t.isdigit() and t != t.lower() and t != t.upper()
                 else 'outside' if not band else 'nolabels' if labels is None
                 else 'mismatch' if lab is None or str(lab).casefold() != t.casefold() else 'probable')
        out.append({'page': x['page'], 'text': t, 'label': lab, 'zone': zone(x), 'band': band, 'edges': edges_words(x), 'group': group})
    return sorted(out, key=lambda c: (c['page'], c['zone']))
